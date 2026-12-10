"""Make the synthetic dataset consistent with CrownHaul's fulfillment rules.

The original generator produced sample orders that the application itself
could never fulfil: most order items were sold by vendors that own no
warehouse, many shipped/delivered orders had no shipment, and shipments were
dated before their orders. This script rebuilds the affected tables from the
orders using the same logic as the running application:

* a vendor can only ship a product from a warehouse it owns that stocks it;
* each historical order is planned with the app's capacity-aware multi-item
  matcher (``app.matching``), with routes and shipping costs from Dijkstra
  over ``delivery_routes`` (``app.routing``);
* shipping is charged once per warehouse used by an order;
* ``orders.total_amount`` = item subtotals + shipping, and the payment amount
  equals the order total, exactly as ``app.orders.place_order`` writes them.

Products that no warehouse-owning vendor sells are given one listing and one
inventory row at an existing warehouse, so their orders stay valid.

The result is deterministic, and running the script again changes nothing.
It reads and writes the CSV files in dataset/ (no database needed):

    python -m scripts.repair_dataset
"""

from __future__ import annotations

import csv
import random
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from app.fulfillment import EligibleOption
from app.matching import (
    MultiItemOrderLine,
    build_candidates_for_line,
    solve_capacity_aware_assignment,
)
from app.orders import build_tracking_number, estimate_delivery_days
from app.routing import RouteGraph, RouteLeg

DATASET = Path(__file__).resolve().parent.parent / "dataset"
SEED = 2026
UNLIMITED = 10**9  # historical orders are planned without depleting today's stock

FULFILLMENT_STATUS = {"PLACED": "ALLOCATED", "PROCESSING": "PROCESSING",
                      "SHIPPED": "SHIPPED", "DELIVERED": "DELIVERED", "CANCELLED": "CANCELLED"}
SHIPMENT_STATUS = {"PLACED": "CREATED", "PROCESSING": "CREATED",
                   "SHIPPED": "IN_TRANSIT", "DELIVERED": "DELIVERED", "CANCELLED": "CANCELLED"}


def read(name: str) -> tuple[list[str], list[dict[str, str]]]:
    with open(DATASET / f"{name}.csv", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def write(name: str, fields: list[str], rows: list[dict[str, object]]) -> None:
    with open(DATASET / f"{name}.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def money(value: float) -> float:
    return round(value + 0.0, 2)


def main() -> None:
    rng = random.Random(SEED)               # new listings / stock
    zone_rng = random.Random(SEED + 1)      # customer home zones
    _, vendors = read("vendors")
    _, products = read("products")
    _, locations = read("locations")
    _, warehouses = read("warehouses")
    vp_fields, listings = read("vendor_products")
    inv_fields, inventory = read("inventory")
    _, routes = read("delivery_routes")
    order_fields, orders = read("orders")
    item_fields, items = read("order_items")
    pay_fields, payments = read("payments")
    ful_fields, _ = read("fulfillment")
    ship_fields, _ = read("shipments")

    vendor_by_id = {row["vendor_id"]: row for row in vendors}
    product_name = {row["product_id"]: row["product_name"] for row in products}
    warehouse_by_id = {row["warehouse_id"]: row for row in warehouses}
    warehouses_of = defaultdict(list)
    for row in warehouses:
        warehouses_of[row["vendor_id"]].append(row)
    owning_vendors = sorted(warehouses_of, key=int)
    listing = {(row["vendor_id"], row["product_id"]): row for row in listings}
    stock = {(row["warehouse_id"], row["product_id"]): row for row in inventory}

    # 1. Products no warehouse-owning vendor sells get one listing + stock.
    def stocked_options(product_id: str) -> list[EligibleOption]:
        options = []
        for vendor_id in owning_vendors:
            vp = listing.get((vendor_id, product_id))
            if vp is None or vp["status"] != "ACTIVE" or vendor_by_id[vendor_id]["status"] != "ACTIVE":
                continue
            for wh in warehouses_of[vendor_id]:
                inv = stock.get((wh["warehouse_id"], product_id))
                if inv is None:
                    continue
                options.append(EligibleOption(
                    product_id=int(product_id), product_name=product_name[product_id],
                    vendor_id=int(vendor_id), vendor_name=vendor_by_id[vendor_id]["vendor_name"],
                    warehouse_id=int(wh["warehouse_id"]), warehouse_name=wh["warehouse_name"],
                    warehouse_location_id=int(wh["location_id"]), price=float(vp["price"]),
                    rating=float(vp["seller_rating"]), stock=int(inv["quantity"]),
                ))
        return options

    ordered_products = sorted({row["product_id"] for row in items}, key=int)
    unstocked = [pid for pid in ordered_products if not stocked_options(pid)]
    next_vp = max(int(row["vendor_product_id"]) for row in listings) + 1
    next_inv = max(int(row["inventory_id"]) for row in inventory) + 1
    for index, product_id in enumerate(unstocked):
        vendor_id = owning_vendors[index % len(owning_vendors)]
        wh = warehouses_of[vendor_id][index % len(warehouses_of[vendor_id])]
        if (vendor_id, product_id) not in listing:
            prices = [float(r["price"]) for r in listings if r["product_id"] == product_id]
            row = {"vendor_product_id": next_vp, "vendor_id": vendor_id, "product_id": product_id,
                   "price": money(sum(prices) / len(prices)),
                   "seller_rating": vendor_by_id[vendor_id]["rating"],
                   "return_days": rng.choice([7, 10, 15]), "status": "ACTIVE"}
            listings.append({k: str(v) for k, v in row.items()})
            listing[(vendor_id, product_id)] = listings[-1]
            next_vp += 1
        inv_row = {"inventory_id": next_inv, "warehouse_id": wh["warehouse_id"], "product_id": product_id,
                   "quantity": rng.randint(20, 90), "reorder_level": rng.choice([5, 10, 15])}
        inventory.append({k: str(v) for k, v in inv_row.items()})
        stock[(wh["warehouse_id"], product_id)] = inventory[-1]
        next_inv += 1

    # 2. Route graph from the CSV (same Dijkstra as the API, bidirectional).
    names = {int(r["location_id"]): r["location_name"] for r in locations}
    adjacency: dict[int, list[RouteLeg]] = {lid: [] for lid in names}
    for r in routes:
        leg = RouteLeg(int(r["route_id"]), int(r["source_location_id"]), int(r["destination_location_id"]),
                       float(r["distance_km"]), int(r["travel_time_min"]), float(r["shipping_cost"]))
        adjacency[leg.source_location_id].append(leg)
        adjacency[leg.destination_location_id].append(
            replace(leg, source_location_id=leg.destination_location_id,
                    destination_location_id=leg.source_location_id))
    graph = RouteGraph(adjacency, names, bidirectional=True)

    # 3. Every customer gets a fixed home delivery zone.
    zones = sorted(int(r["location_id"]) for r in locations if r["location_type"] == "CUSTOMER_ZONE")
    user_ids = sorted({row["user_id"] for row in orders}, key=int)
    home_zone = {uid: zone_rng.choice(zones) for uid in user_ids}

    # 4. Re-plan every order with the app's multi-item matcher.
    items_by_order = defaultdict(list)
    for row in items:
        items_by_order[row["order_id"]].append(row)
    options_cache = {pid: stocked_options(pid) for pid in ordered_products}

    fulfillment_rows, shipment_rows = [], []
    payment_by_order = {row["order_id"]: row for row in payments}
    for order in sorted(orders, key=lambda r: int(r["order_id"])):
        oid, zone = order["order_id"], home_zone[order["user_id"]]
        order_items = sorted(items_by_order[oid], key=lambda r: int(r["order_item_id"]))
        lines, candidates = [], []
        for line_no, item in enumerate(order_items, start=1):
            line = MultiItemOrderLine(line_no, int(item["product_id"]), int(item["quantity"]),
                                      product_name[item["product_id"]])
            options = options_cache[item["product_id"]]
            route_map = {o.warehouse_id: graph.shortest_shipping_route(o.warehouse_location_id, zone)
                         for o in options}
            candidates += [replace(c, available_stock=UNLIMITED)
                           for c in build_candidates_for_line(line, options, route_map)]
            lines.append(line)
        plan = solve_capacity_aware_assignment(lines, candidates)
        if not plan.is_feasible:
            raise SystemExit(f"order {oid}: {plan.message}")

        order_date = datetime.strptime(order["order_date"], "%Y-%m-%d %H:%M:%S")
        by_line = {a.line.line_id: a.candidate for a in plan.assignments}
        charged: set[int] = set()
        days_by_wh: dict[int, int] = {}
        subtotal_sum = shipping_sum = 0.0
        for line_no, item in enumerate(order_items, start=1):
            chosen = by_line[line_no]
            qty = int(item["quantity"])
            item["unit_price"] = str(money(chosen.unit_price))
            item["subtotal"] = str(money(chosen.unit_price * qty))
            subtotal_sum += float(item["subtotal"])
            days = estimate_delivery_days(chosen.route.total_travel_time_min)
            days_by_wh[chosen.warehouse_id] = max(days, days_by_wh.get(chosen.warehouse_id, 0))
            first_for_wh = chosen.warehouse_id not in charged
            charged.add(chosen.warehouse_id)
            fulfillment_rows.append({
                "fulfillment_id": len(fulfillment_rows) + 1, "order_item_id": item["order_item_id"],
                "vendor_id": chosen.vendor_id, "warehouse_id": chosen.warehouse_id,
                "quantity_allocated": qty,
                "shipping_cost": money(chosen.shipping_cost) if first_for_wh else 0.0,
                "estimated_days": days, "fulfillment_status": FULFILLMENT_STATUS[order["order_status"]],
            })
        for wh_id in sorted(charged):
            cost = next(c.shipping_cost for c in by_line.values() if c.warehouse_id == wh_id)
            shipping_sum += money(cost)
            shipment_id = len(shipment_rows) + 1
            shipment_rows.append({
                "shipment_id": shipment_id, "order_id": oid, "warehouse_id": wh_id,
                "destination_location_id": zone, "shipping_cost": money(cost),
                "estimated_delivery_date": (order_date + timedelta(days=days_by_wh[wh_id])).strftime("%Y-%m-%d"),
                "tracking_number": build_tracking_number(shipment_id, int(oid)),
                "shipment_status": SHIPMENT_STATUS[order["order_status"]],
            })
        order["total_amount"] = str(money(subtotal_sum + shipping_sum))
        payment_by_order[oid]["amount"] = order["total_amount"]

    write("vendor_products", vp_fields, listings)
    write("inventory", inv_fields, inventory)
    write("order_items", item_fields, items)
    write("orders", order_fields, orders)
    write("payments", pay_fields, payments)
    write("fulfillment", ful_fields, fulfillment_rows)
    write("shipments", ship_fields, shipment_rows)
    print(f"products given a stocked listing: {len(unstocked)}")
    print(f"orders re-planned: {len(orders)}; fulfillment rows: {len(fulfillment_rows)}; "
          f"shipments: {len(shipment_rows)}")
    print("warehouses per order:", dict(sorted(Counter(
        Counter(r['order_id'] for r in shipment_rows).values()).items())))


if __name__ == "__main__":
    main()
