"""Does CrownHaul's optimizer actually save money?  Replay every order and compare.

Each of the 5,000 historical orders in dataset/ is re-planned under four
fulfillment policies, all using the application's own code for routing
(Dijkstra over delivery_routes), scoring and matching:

* cheapest_listing   - every item from the lowest-price vendor that stocks it
* nearest_warehouse  - every item from the warehouse cheapest to ship from
* per_item_score     - every item from CrownHaul's weighted single-item
                       recommendation (the "CrownHaul Recommended" pick on
                       the product page), chosen item by item
* crownhaul_cart     - CrownHaul's whole-cart optimizer: the exact
                       minimum-cost assignment, shipping charged once per
                       warehouse

For every policy an order costs its item prices plus one shipping charge per
warehouse it uses, and arrives when its slowest shipment does.  Orders are
delivered to the destination recorded in shipments.csv.  Stock levels are
not depleted between historical orders (the same assumption the dataset
repair makes), so every policy sees the same choices.

    python -m scripts.evaluate_optimizer                      # Markdown report to stdout
    python -m scripts.evaluate_optimizer --chart docs/optimizer_evaluation.png
"""

from __future__ import annotations

import argparse
import csv
import statistics
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Sequence

from app.fulfillment import EligibleOption, FulfillmentOption, rank_fulfillment_options
from app.matching import MultiItemOrderLine, build_candidates_for_line, solve_capacity_aware_assignment
from app.orders import estimate_delivery_days
from app.routing import RouteGraph, RouteLeg, RouteResult
from app.scoring import score_fulfillment_options

DATASET = Path(__file__).resolve().parent.parent / "dataset"
UNLIMITED = 10**9
POLICIES = ("cheapest_listing", "nearest_warehouse", "per_item_score", "crownhaul_cart")
LABELS = {
    "cheapest_listing": "Cheapest listing",
    "nearest_warehouse": "Nearest warehouse",
    "per_item_score": "CrownHaul per-item score",
    "crownhaul_cart": "CrownHaul whole-cart optimizer",
}


@dataclass(frozen=True)
class Choice:
    """One item line served from one vendor warehouse."""

    option: EligibleOption
    route: RouteResult


@dataclass(frozen=True)
class OrderOutcome:
    product_cost: float
    shipping_cost: float
    shipments: int
    delivery_days: int
    rating_sum: float = 0.0
    lines: int = 0

    @property
    def total(self) -> float:
        return round(self.product_cost + self.shipping_cost, 2)


def outcome(lines: Sequence[MultiItemOrderLine], choices: Sequence[Choice]) -> OrderOutcome:
    """Cost of serving each line from its choice; shipping once per warehouse."""

    product = sum(c.option.price * line.quantity for line, c in zip(lines, choices, strict=True))
    by_warehouse = {c.option.warehouse_id: c.route for c in choices}
    shipping = sum(route.total_shipping_cost for route in by_warehouse.values())
    days = max(estimate_delivery_days(route.total_travel_time_min) for route in by_warehouse.values())
    rating = sum(c.option.rating for c in choices)
    return OrderOutcome(round(product, 2), round(shipping, 2), len(by_warehouse), days, rating, len(choices))


# --- policies: (lines, options per line, route per warehouse) -> one choice per line ------------
Routes = dict[int, RouteResult]
Policy = Callable[[Sequence[MultiItemOrderLine], Sequence[Sequence[EligibleOption]], Routes], list[Choice]]


def cheapest_listing(lines, options, routes) -> list[Choice]:
    return [Choice(o, routes[o.warehouse_id]) for o in (
        min(opts, key=lambda o: (o.price, routes[o.warehouse_id].total_shipping_cost, o.vendor_id, o.warehouse_id))
        for opts in options)]


def nearest_warehouse(lines, options, routes) -> list[Choice]:
    return [Choice(o, routes[o.warehouse_id]) for o in (
        min(opts, key=lambda o: (routes[o.warehouse_id].total_shipping_cost, o.price, o.vendor_id, o.warehouse_id))
        for opts in options)]


def per_item_score(lines, options, routes) -> list[Choice]:
    """The product page's recommendation, applied to each line separately."""

    choices = []
    for opts in options:
        scores = score_fulfillment_options([
            {"price": o.price, "rating": o.rating, "stock": float(o.stock),
             "shipping_cost": routes[o.warehouse_id].total_shipping_cost} for o in opts])
        ranked = rank_fulfillment_options([
            FulfillmentOption(o, routes[o.warehouse_id], s) for o, s in zip(opts, scores, strict=True)])
        best = ranked[0]
        choices.append(Choice(best.eligible_option, best.route))
    return choices


def crownhaul_cart(lines, options, routes) -> list[Choice]:
    candidates = []
    for line, opts in zip(lines, options, strict=True):
        candidates += [replace(c, available_stock=UNLIMITED)
                       for c in build_candidates_for_line(line, opts, {o.warehouse_id: routes[o.warehouse_id] for o in opts})]
    plan = solve_capacity_aware_assignment(lines, candidates)
    if not plan.is_feasible:
        raise ValueError(plan.message)
    by_line = {a.line.line_id: a.candidate for a in plan.assignments}
    option_of = {(o.vendor_id, o.warehouse_id, o.product_id): o for opts in options for o in opts}
    return [Choice(option_of[(c.vendor_id, c.warehouse_id, c.product_id)], c.route)
            for c in (by_line[line.line_id] for line in lines)]


POLICY_FUNCTIONS: dict[str, Policy] = {
    "cheapest_listing": cheapest_listing,
    "nearest_warehouse": nearest_warehouse,
    "per_item_score": per_item_score,
    "crownhaul_cart": crownhaul_cart,
}


# --- dataset ---------------------------------------------------------------------------------
def read(name: str, dataset: Path) -> list[dict[str, str]]:
    with open(dataset / f"{name}.csv", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def load(dataset: Path = DATASET, shipping_scale: float = 1.0):
    vendors = {r["vendor_id"]: r for r in read("vendors", dataset)}
    names = {r["product_id"]: r["product_name"] for r in read("products", dataset)}
    listing = {(r["vendor_id"], r["product_id"]): r for r in read("vendor_products", dataset)}
    warehouses = read("warehouses", dataset)
    stock = {(r["warehouse_id"], r["product_id"]): int(r["quantity"]) for r in read("inventory", dataset)}

    options: dict[str, list[EligibleOption]] = defaultdict(list)
    for wh in warehouses:
        for (warehouse_id, product_id), quantity in stock.items():
            if warehouse_id != wh["warehouse_id"]:
                continue
            vp = listing.get((wh["vendor_id"], product_id))
            if vp is None or vp["status"] != "ACTIVE" or vendors[wh["vendor_id"]]["status"] != "ACTIVE":
                continue
            options[product_id].append(EligibleOption(
                product_id=int(product_id), product_name=names[product_id], vendor_id=int(wh["vendor_id"]),
                vendor_name=vendors[wh["vendor_id"]]["vendor_name"], warehouse_id=int(warehouse_id),
                warehouse_name=wh["warehouse_name"], warehouse_location_id=int(wh["location_id"]),
                price=float(vp["price"]), rating=float(vp["seller_rating"]), stock=quantity))

    locations = {int(r["location_id"]): r["location_name"] for r in read("locations", dataset)}
    adjacency: dict[int, list[RouteLeg]] = {lid: [] for lid in locations}
    for r in read("delivery_routes", dataset):
        leg = RouteLeg(int(r["route_id"]), int(r["source_location_id"]), int(r["destination_location_id"]),
                       float(r["distance_km"]), int(r["travel_time_min"]),
                       float(r["shipping_cost"]) * shipping_scale)
        adjacency[leg.source_location_id].append(leg)
        adjacency[leg.destination_location_id].append(
            replace(leg, source_location_id=leg.destination_location_id,
                    destination_location_id=leg.source_location_id))
    graph = RouteGraph(adjacency, locations, bidirectional=True)

    destination = {r["order_id"]: int(r["destination_location_id"]) for r in read("shipments", dataset)}
    lines_by_order: dict[str, list[MultiItemOrderLine]] = defaultdict(list)
    for r in sorted(read("order_items", dataset), key=lambda r: int(r["order_item_id"])):
        lines = lines_by_order[r["order_id"]]
        lines.append(MultiItemOrderLine(len(lines) + 1, int(r["product_id"]), int(r["quantity"]),
                                        names[r["product_id"]]))
    return options, graph, destination, lines_by_order


def evaluate(dataset: Path = DATASET, shipping_scale: float = 1.0) -> dict[str, dict[str, OrderOutcome]]:
    """Return {policy: {order_id: outcome}} for every order.

    ``shipping_scale`` multiplies every route's shipping cost, to test how the
    policies compare when shipping is a larger share of the order value.
    """

    options, graph, destination, lines_by_order = load(dataset, shipping_scale)
    route_cache: dict[tuple[int, int], RouteResult] = {}
    results: dict[str, dict[str, OrderOutcome]] = {p: {} for p in POLICIES}
    for order_id, lines in sorted(lines_by_order.items(), key=lambda kv: int(kv[0])):
        zone = destination[order_id]
        line_options = [options[str(line.product_id)] for line in lines]
        routes: Routes = {}
        for opts in line_options:
            for o in opts:
                key = (o.warehouse_location_id, zone)
                if key not in route_cache:
                    route_cache[key] = graph.shortest_shipping_route(*key)
                routes[o.warehouse_id] = route_cache[key]
        for policy in POLICIES:
            choices = POLICY_FUNCTIONS[policy](lines, line_options, routes)
            results[policy][order_id] = outcome(lines, choices)
    return results


# --- report --------------------------------------------------------------------------------------
def summarize(results: dict[str, dict[str, OrderOutcome]]) -> dict[str, dict[str, float]]:
    optimizer = results["crownhaul_cart"]
    summary = {}
    for policy in POLICIES:
        rows = results[policy]
        savings = [(rows[o].total - optimizer[o].total) / rows[o].total * 100 for o in rows]
        summary[policy] = {
            "orders": len(rows),
            "product": sum(r.product_cost for r in rows.values()),
            "shipping": sum(r.shipping_cost for r in rows.values()),
            "total": sum(r.total for r in rows.values()),
            "shipments": sum(r.shipments for r in rows.values()),
            "avg_shipments": statistics.mean(r.shipments for r in rows.values()),
            "avg_days": statistics.mean(r.delivery_days for r in rows.values()),
            "avg_rating": sum(r.rating_sum for r in rows.values()) / sum(r.lines for r in rows.values()),
            "optimizer_cheaper": sum(1 for o in rows if optimizer[o].total < rows[o].total - 0.005),
            "optimizer_dearer": sum(1 for o in rows if optimizer[o].total > rows[o].total + 0.005),
            "median_saving_pct": statistics.median(savings),
            "max_saving_pct": max(savings),
        }
    return summary


def sensitivity(scales: Sequence[float], dataset: Path = DATASET) -> list[dict[str, float]]:
    rows = []
    for scale in scales:
        summary = summarize(evaluate(dataset, scale))
        best = summary["crownhaul_cart"]
        row = {"scale": scale, "shipping_share": best["shipping"] / best["total"] * 100,
               "avg_shipments": best["avg_shipments"]}
        for policy in POLICIES[:-1]:
            row[policy] = (summary[policy]["total"] / best["total"] - 1) * 100
            row[policy + "_rs"] = summary[policy]["total"] - best["total"]
        rows.append(row)
    return rows


def sensitivity_report(rows: list[dict[str, float]]) -> str:
    out = ["", "## How the result depends on shipping cost\n",
           "The table repeats the whole evaluation with every route's shipping cost multiplied: below 1x is "
           "cheaper freight (shared truckloads), above 1x is costlier freight (heavier or bulkier goods). Each "
           "cell is how much more that policy costs than the whole-cart optimizer, over all 5,000 orders.\n",
           "| Shipping cost × | Shipping share of total | Cheapest listing | Nearest warehouse | CrownHaul per-item score | Optimizer's avg shipments / order |",
           "|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        cells = " | ".join(f"+{r[p]:.2f}% (Rs. {r[p + '_rs'] / 1e5:,.1f} lakh)" for p in POLICIES[:-1])
        out.append(f"| {r['scale']:g} | {r['shipping_share']:.1f}% | {cells} | {r['avg_shipments']:.2f} |")
    return "\n".join(out) + "\n"


def money(value: float) -> str:
    return f"Rs. {value:,.2f}"


def report(summary: dict[str, dict[str, float]]) -> str:
    best = summary["crownhaul_cart"]
    out = ["# Optimizer evaluation: 5,000 orders, four policies\n",
           "Generated by `python -m scripts.evaluate_optimizer`. Every historical order is re-planned under each "
           "policy with the application's own Dijkstra routing, scoring and matching code. An order costs its "
           "item prices plus one shipping charge per warehouse used, and arrives when its slowest shipment does.\n",
           "## Totals\n",
           "| Policy | Item cost | Shipping | Total cost | vs. optimizer | Shipments | Avg shipments / order | Avg delivery (days) | Avg seller rating |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for policy in POLICIES:
        s = summary[policy]
        pct = (s['total'] / best['total'] - 1) * 100
        pct_text = "<0.01%" if 0 < pct < 0.005 else f"+{pct:.2f}%"
        gap = "—" if policy == "crownhaul_cart" else f"+{money(s['total'] - best['total'])} ({pct_text})"
        out.append(f"| {LABELS[policy]} | {money(s['product'])} | {money(s['shipping'])} | {money(s['total'])} | {gap} "
                   f"| {s['shipments']:,} | {s['avg_shipments']:.2f} | {s['avg_days']:.2f} | {s['avg_rating']:.2f} |")
    out += ["", "## Order by order\n",
            "| Compared with | Orders where the optimizer is cheaper | Orders where it costs more | Median saving per order | Largest saving |",
            "|---|---:|---:|---:|---:|"]
    for policy in POLICIES[:-1]:
        s = summary[policy]
        out.append(f"| {LABELS[policy]} | {s['optimizer_cheaper']:,} of {s['orders']:,} ({s['optimizer_cheaper'] / s['orders'] * 100:.1f}%) "
                   f"| {s['optimizer_dearer']} | {s['median_saving_pct']:.2f}% | {s['max_saving_pct']:.2f}% |")
    cheapest, score = summary["cheapest_listing"], summary["per_item_score"]
    never_dearer = all(summary[p]["optimizer_dearer"] == 0 for p in POLICIES[:-1])
    share = best["shipping"] / best["total"] * 100
    per_shipment = best["shipping"] / best["shipments"]
    gap_cheapest = (cheapest["total"] / best["total"] - 1) * 100
    if gap_cheapest < 0.1:
        cheapest_finding = (f"* **It barely beats buying every item at its cheapest listing** "
                            f"({money(cheapest['total'] - best['total'])} over all orders). Shipping is only "
                            f"{share:.1f}% of what customers pay, so combining items into fewer shipments saves little.")
    else:
        cheapest_finding = (f"* **It saves {money(cheapest['total'] - best['total'])} ({gap_cheapest:.2f}%) against buying "
                            f"every item at its cheapest listing,** cheaper on {cheapest['optimizer_cheaper']:,} orders "
                            f"and by up to {cheapest['max_saving_pct']:.0f}% on a single order. It pays slightly more for "
                            f"items ({money(best['product'] - cheapest['product'])}) to save far more on shipping "
                            f"({money(cheapest['shipping'] - best['shipping'])}) by sending "
                            f"{cheapest['shipments'] - best['shipments']:,} fewer shipments. Shipping averages "
                            f"{money(per_shipment)} per shipment, {share:.1f}% of what customers pay.")
    out += ["", "## Findings\n",
            "* **The optimizer is never beaten.** "
            + ("On every one of the orders it costs no more than any other policy, "
               if never_dearer else "It costs more than another policy on some orders, ")
            + "as expected from an exact minimum-cost search.",
            cheapest_finding,
            f"* **The product page's per-item recommendation costs {(score['total'] / best['total'] - 1) * 100:.2f}% "
            f"more** ({money(score['total'] - best['total'])}). That is by design: it scores each item on its own, "
            f"weighing seller rating and stock as well as price and shipping, so it cannot see that two items could "
            f"share one shipment (average seller rating of its picks: {score['avg_rating']:.2f}, optimizer: "
            f"{best['avg_rating']:.2f}).",
            "* **The cheaper the goods relative to freight, the more the optimizer matters;** the last section "
            "shows the gap at other freight rates.",
            "",
            "## Limitations\n",
            "* The data is synthetic; prices are not real market data.",
            "* Geography is modelled, not routed: real city coordinates, road distance = straight-line distance "
            "x 1.25, a road network joining each city to its 3 nearest, Rs. 25 per km and 275 km per day "
            "(`scripts/build_geography.py`). Long routes come out up to about 20% longer than real highways, and "
            "every shipment is priced as a dedicated small truck, which overstates freight for small orders.",
            "* The sample orders' stored fulfillment was produced by this optimizer when the dataset was repaired "
            "(`scripts/repair_dataset.py`). The comparison does not use it: every policy re-plans each order's items "
            "from scratch, so no policy is favoured.",
            "* Stock is not depleted between historical orders, so every policy sees the same options. With "
            "depletion, early orders could take stock that later orders need under any policy."]
    if best["avg_days"] <= 1.0:
        out.append("* Every delivery route takes under 24 hours, so delivery time cannot separate the policies.")
    return "\n".join(out) + "\n"


def draw_chart(rows: list[dict[str, float]], path: str) -> None:
    """Line chart: extra cost of each policy over the optimizer vs shipping share."""

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    shares = [r["shipping_share"] for r in rows]
    style = {"cheapest_listing": ("#6b7785", "o"), "nearest_warehouse": ("#e3a33b", "s"),
             "per_item_score": ("#7fb8ad", "^")}
    fig, ax = plt.subplots(figsize=(7.5, 4.2), dpi=160)
    ax.axhline(0, color="#167b72", linewidth=2)
    ax.text(shares[-1], 0.06, "CrownHaul whole-cart optimizer (minimum cost)", color="#167b72",
            ha="right", va="bottom", fontsize=8.5)
    ends = {}
    for policy, (color, marker) in style.items():
        values = [r[policy] for r in rows]
        ax.plot(shares, values, color=color, marker=marker, linewidth=1.6, markersize=4.5)
        ends[policy] = values[-1]
    # Direct labels at the line ends, nudged apart so they never overlap.
    span = max(ends.values()) or 1.0
    placed: list[float] = []
    for policy in sorted(ends, key=ends.get):
        y = ends[policy]
        if placed and y - placed[-1] < 0.07 * span:
            y = placed[-1] + 0.07 * span
        placed.append(y)
        ax.text(shares[-1] + 0.6, y, LABELS[policy], color=style[policy][0], va="center", fontsize=8.5)
    for r in rows:
        if r["scale"] == 1:
            ax.axvline(r["shipping_share"], color="#9aa5b1", linestyle="--", linewidth=1)
            ax.text(r["shipping_share"] + 0.5, ax.get_ylim()[1] * 0.97, "CrownHaul data\n(Rs. 25/km)",
                    color="#6b7785", fontsize=8, va="top")
    ax.set_xlabel("Shipping as a share of total order cost (%)")
    ax.set_ylabel("Extra cost vs. the optimizer (%)")
    ax.set_title("Extra cost of simpler fulfillment policies, 5,000 orders", fontsize=11)
    ax.set_xlim(0, shares[-1] * 1.45)
    ax.set_ylim(bottom=-0.1)
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#e5e7eb", linewidth=0.8)
    fig.tight_layout()
    fig.savefig(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--chart", help="also write the sensitivity chart (PNG) to this path")
    parser.add_argument("--sensitivity", default="0.1,0.25,0.5,1,2",
                        help="comma-separated shipping-cost multipliers ('' to skip)")
    args = parser.parse_args()
    summary = summarize(evaluate())
    print(report(summary), end="")
    if args.sensitivity:
        rows = sensitivity([float(x) for x in args.sensitivity.split(",")])
        print(sensitivity_report(rows), end="")
        if args.chart:
            draw_chart(rows, args.chart)
            print(f"\n![Extra cost of simpler policies as shipping grows]({Path(args.chart).name})")


if __name__ == "__main__":
    main()
