"""Consistency checks on the synthetic dataset in dataset/ (no database needed).

These mirror the schema constraints and the rules the application follows when
it places an order, so the sample data behaves like orders placed by the app.
"""

from __future__ import annotations

import csv
import unittest
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

DATASET = Path(__file__).resolve().parent.parent / "dataset"


def load(name: str) -> list[dict[str, str]]:
    with open(DATASET / f"{name}.csv", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


class DatasetConsistencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.t = {name: load(name) for name in (
            "categories", "users", "vendors", "products", "locations", "vendor_products",
            "warehouses", "inventory", "orders", "order_items", "payments",
            "delivery_routes", "fulfillment", "shipments", "reviews")}

    def ids(self, table: str, column: str) -> set[str]:
        return {row[column] for row in self.t[table]}

    def test_primary_keys_are_unique(self) -> None:
        for table, column in [("orders", "order_id"), ("order_items", "order_item_id"),
                              ("payments", "payment_id"), ("fulfillment", "fulfillment_id"),
                              ("shipments", "shipment_id"), ("inventory", "inventory_id"),
                              ("vendor_products", "vendor_product_id")]:
            values = [row[column] for row in self.t[table]]
            self.assertEqual(len(values), len(set(values)), table)

    def test_unique_constraints(self) -> None:
        vp = Counter((r["vendor_id"], r["product_id"]) for r in self.t["vendor_products"])
        inv = Counter((r["warehouse_id"], r["product_id"]) for r in self.t["inventory"])
        self.assertEqual(max(vp.values()), 1)
        self.assertEqual(max(inv.values()), 1)
        self.assertEqual(len(self.ids("shipments", "tracking_number")), len(self.t["shipments"]))
        self.assertEqual(len(self.ids("payments", "order_id")), len(self.t["payments"]))

    def test_foreign_keys_resolve(self) -> None:
        checks = [("order_items", "order_id", "orders"), ("order_items", "product_id", "products"),
                  ("payments", "order_id", "orders"), ("fulfillment", "order_item_id", "order_items"),
                  ("fulfillment", "warehouse_id", "warehouses"), ("fulfillment", "vendor_id", "vendors"),
                  ("shipments", "order_id", "orders"), ("shipments", "warehouse_id", "warehouses"),
                  ("inventory", "warehouse_id", "warehouses"), ("inventory", "product_id", "products"),
                  ("vendor_products", "vendor_id", "vendors"), ("vendor_products", "product_id", "products")]
        for child, column, parent in checks:
            missing = {r[column] for r in self.t[child]} - self.ids(parent, column)
            self.assertFalse(missing, f"{child}.{column} -> {parent}")
        locations = self.ids("locations", "location_id")
        self.assertFalse({r["destination_location_id"] for r in self.t["shipments"]} - locations)

    def test_every_item_is_fulfilled_by_a_stocking_vendor_warehouse(self) -> None:
        owner = {r["warehouse_id"]: r["vendor_id"] for r in self.t["warehouses"]}
        listed = {(r["vendor_id"], r["product_id"]) for r in self.t["vendor_products"]}
        stocked = {(r["warehouse_id"], r["product_id"]) for r in self.t["inventory"]}
        items = {r["order_item_id"]: r for r in self.t["order_items"]}
        per_item = Counter(r["order_item_id"] for r in self.t["fulfillment"])
        self.assertEqual(set(per_item), set(items), "every order item needs fulfillment")
        for row in self.t["fulfillment"]:
            item = items[row["order_item_id"]]
            self.assertEqual(owner[row["warehouse_id"]], row["vendor_id"])
            self.assertIn((row["vendor_id"], item["product_id"]), listed)
            self.assertIn((row["warehouse_id"], item["product_id"]), stocked)
            self.assertEqual(int(row["quantity_allocated"]), int(item["quantity"]))

    def test_money_adds_up(self) -> None:
        subtotal = defaultdict(float)
        for r in self.t["order_items"]:
            self.assertAlmostEqual(float(r["subtotal"]), int(r["quantity"]) * float(r["unit_price"]), places=2)
            subtotal[r["order_id"]] += float(r["subtotal"])
        shipping = defaultdict(float)
        for r in self.t["shipments"]:
            shipping[r["order_id"]] += float(r["shipping_cost"])
        item_order = {r["order_item_id"]: r["order_id"] for r in self.t["order_items"]}
        fulfil_shipping = defaultdict(float)
        for r in self.t["fulfillment"]:
            fulfil_shipping[item_order[r["order_item_id"]]] += float(r["shipping_cost"])
        payment = {r["order_id"]: float(r["amount"]) for r in self.t["payments"]}
        for order in self.t["orders"]:
            oid, total = order["order_id"], float(order["total_amount"])
            self.assertAlmostEqual(total, subtotal[oid] + shipping[oid], places=2, msg=oid)
            self.assertAlmostEqual(fulfil_shipping[oid], shipping[oid], places=2, msg=oid)
            self.assertAlmostEqual(payment[oid], total, places=2, msg=oid)

    def test_shipments_match_orders(self) -> None:
        orders = {r["order_id"]: r for r in self.t["orders"]}
        zones = {r["location_id"] for r in self.t["locations"] if r["location_type"] == "CUSTOMER_ZONE"}
        expected_status = {"PLACED": "CREATED", "PROCESSING": "CREATED", "SHIPPED": "IN_TRANSIT",
                           "DELIVERED": "DELIVERED", "CANCELLED": "CANCELLED"}
        item_order = {r["order_item_id"]: r["order_id"] for r in self.t["order_items"]}
        fulfil_wh = defaultdict(set)
        for r in self.t["fulfillment"]:
            fulfil_wh[item_order[r["order_item_id"]]].add(r["warehouse_id"])
        ship_wh = defaultdict(set)
        for s in self.t["shipments"]:
            order = orders[s["order_id"]]
            ship_wh[s["order_id"]].add(s["warehouse_id"])
            self.assertIn(s["destination_location_id"], zones)
            self.assertEqual(s["shipment_status"], expected_status[order["order_status"]])
            ordered = datetime.strptime(order["order_date"][:10], "%Y-%m-%d")
            self.assertGreater(datetime.strptime(s["estimated_delivery_date"], "%Y-%m-%d"), ordered)
        self.assertEqual(dict(ship_wh), dict(fulfil_wh), "one shipment per fulfilling warehouse")


if __name__ == "__main__":
    unittest.main()
