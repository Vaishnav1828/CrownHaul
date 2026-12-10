"""Database-independent tests for capacity-aware multi-item matching."""

from __future__ import annotations

import unittest

from app.fulfillment import EligibleOption
from app.matching import (
    MAX_ORDER_LINES,
    MatchingCandidate,
    normalize_order_items,
    MultiItemOrderLine,
    build_candidates_for_line,
    solve_capacity_aware_assignment,
)
from app.routing import RouteResult
from app.scoring import ScoreBreakdown


def route(cost: float = 20.0) -> RouteResult:
    return RouteResult((1, 2), ("Warehouse", "Customer"), (), cost, 10.0, 60)


def candidate(
    line: MultiItemOrderLine,
    *,
    vendor_id: int,
    warehouse_id: int,
    stock: int,
    unit_price: float,
    shipping_cost: float = 20.0,
) -> MatchingCandidate:
    return MatchingCandidate(
        line_id=line.line_id,
        product_id=line.product_id,
        product_name=line.product_name or f"Product {line.product_id}",
        quantity=line.quantity,
        vendor_id=vendor_id,
        vendor_name=f"Vendor {vendor_id}",
        warehouse_id=warehouse_id,
        warehouse_name=f"Warehouse {warehouse_id}",
        warehouse_location_id=warehouse_id,
        available_stock=stock,
        unit_price=unit_price,
        rating=4.0,
        product_cost=round(unit_price * line.quantity, 2),
        route=route(shipping_cost),
        score=ScoreBreakdown(50, 50, 50, 50, 50),
    )


class MatchingTests(unittest.TestCase):
    def test_candidate_generation_filters_unreachable_routes(self) -> None:
        line = MultiItemOrderLine(1, 114, 2, "Orion Mobile 114")
        options = [
            EligibleOption(114, "Orion Mobile 114", 1, "Vendor 1", 1, "W1", 1, 100, 4, 10),
            EligibleOption(114, "Orion Mobile 114", 2, "Vendor 2", 2, "W2", 2, 90, 5, 10),
        ]
        candidates = build_candidates_for_line(line, options, {1: route(), 2: None})
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].warehouse_id, 1)
        self.assertEqual(candidates[0].product_cost, 200.0)

    def test_capacity_forces_an_alternate_warehouse(self) -> None:
        first = MultiItemOrderLine(1, 114, 3, "A")
        second = MultiItemOrderLine(2, 114, 3, "A")
        candidates = [
            candidate(first, vendor_id=1, warehouse_id=1, stock=5, unit_price=10),
            candidate(first, vendor_id=2, warehouse_id=2, stock=3, unit_price=20),
            candidate(second, vendor_id=1, warehouse_id=1, stock=5, unit_price=10),
            candidate(second, vendor_id=2, warehouse_id=2, stock=3, unit_price=20),
        ]
        result = solve_capacity_aware_assignment([first, second], candidates)
        self.assertTrue(result.is_feasible)
        self.assertEqual({a.candidate.warehouse_id for a in result.assignments}, {1, 2})

    def test_infeasible_capacity_returns_clear_result(self) -> None:
        first = MultiItemOrderLine(1, 114, 3, "A")
        second = MultiItemOrderLine(2, 114, 3, "A")
        candidates = [
            candidate(first, vendor_id=1, warehouse_id=1, stock=5, unit_price=10),
            candidate(second, vendor_id=1, warehouse_id=1, stock=5, unit_price=10),
        ]
        result = solve_capacity_aware_assignment([first, second], candidates)
        self.assertFalse(result.is_feasible)
        self.assertIn("No feasible capacity-aware assignment", result.message or "")

    def test_minimum_cost_assignment_is_selected(self) -> None:
        line = MultiItemOrderLine(1, 25, 1, "B")
        result = solve_capacity_aware_assignment(
            [line],
            [
                candidate(line, vendor_id=1, warehouse_id=1, stock=5, unit_price=100, shipping_cost=50),
                candidate(line, vendor_id=2, warehouse_id=2, stock=5, unit_price=90, shipping_cost=10),
            ],
        )
        self.assertEqual(result.assignments[0].candidate.vendor_id, 2)
        self.assertEqual(result.total_cost, 100.0)

    def test_shipping_is_charged_once_for_a_shared_facility(self) -> None:
        first = MultiItemOrderLine(1, 25, 1, "B")
        second = MultiItemOrderLine(2, 67, 2, "C")
        result = solve_capacity_aware_assignment(
            [first, second],
            [
                candidate(first, vendor_id=1, warehouse_id=1, stock=5, unit_price=100, shipping_cost=30),
                candidate(second, vendor_id=1, warehouse_id=1, stock=5, unit_price=50, shipping_cost=30),
            ],
        )
        self.assertEqual(result.total_product_cost, 200.0)
        self.assertEqual(result.total_shipping_cost, 30.0)
        self.assertEqual(result.total_cost, 230.0)
        self.assertEqual(result.fragmentation_count, 0)

    def test_cart_size_is_capped(self) -> None:
        items = [{"product_id": 1, "quantity": 1}] * MAX_ORDER_LINES
        self.assertEqual(len(normalize_order_items(items)), MAX_ORDER_LINES)
        with self.assertRaisesRegex(ValueError, "At most"):
            normalize_order_items(items + [{"product_id": 1, "quantity": 1}])


if __name__ == "__main__":
    unittest.main()
