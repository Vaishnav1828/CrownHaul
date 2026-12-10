"""Tests for the optimizer evaluation (scripts/evaluate_optimizer.py)."""

from __future__ import annotations

import unittest

from app.fulfillment import EligibleOption
from app.matching import MultiItemOrderLine
from app.routing import RouteResult
from scripts import evaluate_optimizer as ev


def option(product: int, warehouse: int, price: float, rating: float = 4.0) -> EligibleOption:
    return EligibleOption(product, f"P{product}", warehouse, f"V{warehouse}", warehouse, f"W{warehouse}",
                          warehouse, price, rating, 50)


def route(cost: float, minutes: int = 120) -> RouteResult:
    return RouteResult((1, 2), ("a", "b"), (), cost, 10.0, minutes)


# Two items. Warehouse 1 sells both; warehouse 2 sells item 2 a little cheaper
# but is a separate shipment.  With expensive shipping, consolidating at
# warehouse 1 is cheaper overall than buying item 2 at its cheapest listing.
LINES = [MultiItemOrderLine(1, 10, 1, "P10"), MultiItemOrderLine(2, 20, 1, "P20")]
OPTIONS = [[option(10, 1, 100.0)],
           [option(20, 1, 60.0, rating=3.5), option(20, 2, 50.0, rating=4.8)]]
ROUTES = {1: route(30.0), 2: route(30.0)}


class PolicyTests(unittest.TestCase):
    def test_cheapest_listing_splits_the_order(self) -> None:
        result = ev.outcome(LINES, ev.cheapest_listing(LINES, OPTIONS, ROUTES))
        self.assertEqual((result.product_cost, result.shipping_cost, result.shipments), (150.0, 60.0, 2))
        self.assertEqual(result.total, 210.0)

    def test_whole_cart_optimizer_consolidates(self) -> None:
        result = ev.outcome(LINES, ev.crownhaul_cart(LINES, OPTIONS, ROUTES))
        self.assertEqual((result.product_cost, result.shipping_cost, result.shipments), (160.0, 30.0, 1))
        self.assertEqual(result.total, 190.0)

    def test_shipping_is_charged_once_per_warehouse(self) -> None:
        choices = [ev.Choice(OPTIONS[0][0], ROUTES[1]), ev.Choice(OPTIONS[1][0], ROUTES[1])]
        self.assertEqual(ev.outcome(LINES, choices).shipping_cost, 30.0)

    def test_delivery_waits_for_the_slowest_shipment(self) -> None:
        slow = {1: route(30.0, minutes=60), 2: route(30.0, minutes=3000)}
        result = ev.outcome(LINES, ev.cheapest_listing(LINES, OPTIONS, slow))
        self.assertEqual(result.delivery_days, 3)


class DatasetEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.results = ev.evaluate()

    def test_every_order_is_evaluated_under_every_policy(self) -> None:
        sizes = {policy: len(rows) for policy, rows in self.results.items()}
        self.assertEqual(set(sizes.values()), {5000})

    def test_optimizer_never_costs_more_than_any_policy(self) -> None:
        best = self.results["crownhaul_cart"]
        for policy in ev.POLICIES[:-1]:
            worse = [o for o, r in self.results[policy].items() if best[o].total > r.total + 0.005]
            self.assertEqual(worse, [], policy)

    def test_more_expensive_shipping_widens_the_gap(self) -> None:
        cheap = ev.summarize(self.results)
        costly = ev.summarize(ev.evaluate(shipping_scale=100))
        gap = lambda s: s["cheapest_listing"]["total"] / s["crownhaul_cart"]["total"] - 1  # noqa: E731
        self.assertGreater(gap(costly), gap(cheap))


if __name__ == "__main__":
    unittest.main()
