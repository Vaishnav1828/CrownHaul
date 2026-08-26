"""Unit tests that do not connect to Oracle."""

from __future__ import annotations

import unittest

from app.fulfillment import (
    EligibleOption,
    FulfillmentOption,
    filter_options_by_quantity,
    rank_fulfillment_options,
    validate_quantity,
)
from app.routing import RouteGraph, RouteLeg, RouteResult
from app.scoring import ScoreBreakdown, score_fulfillment_options


def make_eligible_option(
    *, vendor_id: int = 1, warehouse_id: int = 1, price: float = 100.0,
    rating: float = 4.0, stock: int = 10,
) -> EligibleOption:
    return EligibleOption(
        product_id=1,
        product_name="Test Product",
        vendor_id=vendor_id,
        vendor_name=f"Vendor {vendor_id}",
        warehouse_id=warehouse_id,
        warehouse_name=f"Warehouse {warehouse_id}",
        warehouse_location_id=warehouse_id,
        price=price,
        rating=rating,
        stock=stock,
    )


def make_route(cost: float) -> RouteResult:
    return RouteResult((1, 2), ("Start", "Target"), (), cost, 0.0, 0)


class FulfillmentRuleTests(unittest.TestCase):
    def test_invalid_quantity_is_rejected(self) -> None:
        for quantity in (0, -1):
            with self.subTest(quantity=quantity):
                with self.assertRaisesRegex(ValueError, "greater than zero"):
                    validate_quantity(quantity)

    def test_quantity_filtering_excludes_insufficient_stock(self) -> None:
        options = [make_eligible_option(vendor_id=1, stock=17), make_eligible_option(vendor_id=2, stock=20)]
        eligible = filter_options_by_quantity(options, 20)
        self.assertEqual([option.vendor_id for option in eligible], [2])

    def test_scoring_exposes_expected_component_scores(self) -> None:
        scores = score_fulfillment_options(
            [
                {"price": 100, "rating": 4, "stock": 5, "shipping_cost": 10},
                {"price": 200, "rating": 5, "stock": 10, "shipping_cost": 20},
            ]
        )
        self.assertEqual(scores[0].price_score, 100.0)
        self.assertEqual(scores[0].rating_score, 0.0)
        self.assertEqual(scores[0].shipping_score, 100.0)
        self.assertEqual(scores[0].final_score, 65.0)

    def test_tie_breaking_is_deterministic(self) -> None:
        score = ScoreBreakdown(50, 50, 50, 50, 75)
        high_shipping = FulfillmentOption(make_eligible_option(vendor_id=1, price=90, rating=5), make_route(200), score)
        low_shipping = FulfillmentOption(make_eligible_option(vendor_id=2, price=110, rating=4), make_route(100), score)
        ranked = rank_fulfillment_options([high_shipping, low_shipping])
        self.assertEqual(ranked[0].eligible_option.vendor_id, 2)

    def test_unreachable_route_returns_none(self) -> None:
        leg = RouteLeg(1, 1, 2, 10.0, 10, 20.0)
        graph = RouteGraph({1: [leg], 2: [], 3: []}, {1: "A", 2: "B", 3: "C"}, bidirectional=False)
        self.assertIsNone(graph.shortest_shipping_route(1, 3))


if __name__ == "__main__":
    unittest.main()
