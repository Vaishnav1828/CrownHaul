"""Capacity-aware bipartite assignment for multi-item fulfillment planning.

This is a fixed-charge bipartite assignment rather than a simple one-to-one
matching: a vendor warehouse can serve several order lines, constrained by
its inventory for each product.  Shipping is charged once per selected
vendor warehouse, which favors consolidated fulfillment.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

import oracledb

from .db import get_connection
from .fulfillment import EligibleOption, find_eligible_vendor_warehouse_options, validate_quantity
from .routing import RouteResult, load_route_graph
from .scoring import ScoreBreakdown, score_fulfillment_options


# The exact search grows exponentially with the number of lines, so planning
# requests are limited to a cart size that always solves quickly.
MAX_ORDER_LINES = 10


class MatchingProductNotFoundError(ValueError):
    """Raised when one requested product does not exist."""


class MatchingLocationNotFoundError(ValueError):
    """Raised when the delivery location does not exist."""


@dataclass(frozen=True)
class MultiItemOrderLine:
    line_id: int
    product_id: int
    quantity: int
    product_name: str | None = None


@dataclass(frozen=True)
class MatchingCandidate:
    line_id: int
    product_id: int
    product_name: str
    quantity: int
    vendor_id: int
    vendor_name: str
    warehouse_id: int
    warehouse_name: str
    warehouse_location_id: int
    available_stock: int
    unit_price: float
    rating: float
    product_cost: float
    route: RouteResult
    score: ScoreBreakdown

    @property
    def shipping_cost(self) -> float:
        return self.route.total_shipping_cost

    @property
    def facility_key(self) -> tuple[int, int]:
        return self.vendor_id, self.warehouse_id

    @property
    def inventory_key(self) -> tuple[int, int]:
        return self.warehouse_id, self.product_id


@dataclass(frozen=True)
class MatchingAssignment:
    line: MultiItemOrderLine
    candidate: MatchingCandidate
    allocated_quantity: int
    selection_reason: str

    @property
    def product_cost(self) -> float:
        return self.candidate.product_cost


@dataclass(frozen=True)
class MultiItemMatchingResult:
    order_items: tuple[MultiItemOrderLine, ...]
    candidates: tuple[MatchingCandidate, ...]
    assignments: tuple[MatchingAssignment, ...]
    total_product_cost: float
    total_shipping_cost: float
    total_cost: float
    fulfillment_centers: tuple[tuple[int, int], ...]
    fragmentation_count: int
    split_count: int
    message: str | None = None

    @property
    def is_feasible(self) -> bool:
        return bool(self.assignments) and len(self.assignments) == len(self.order_items)


def normalize_order_items(items: Sequence[Mapping[str, int]]) -> list[MultiItemOrderLine]:
    """Validate external order-item dictionaries while preserving line identity."""

    if not items:
        raise ValueError("At least one order item is required.")
    if len(items) > MAX_ORDER_LINES:
        raise ValueError(f"At most {MAX_ORDER_LINES} order items can be planned at once.")
    normalized: list[MultiItemOrderLine] = []
    for line_id, item in enumerate(items, start=1):
        try:
            product_id = int(item["product_id"])
            quantity = int(item["quantity"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("Each item must contain integer product_id and quantity values.") from error
        if product_id <= 0:
            raise ValueError("product_id must be greater than zero.")
        validate_quantity(quantity)
        normalized.append(MultiItemOrderLine(line_id, product_id, quantity))
    return normalized


def _validate_location(connection: oracledb.Connection, customer_location_id: int) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT 1 FROM locations WHERE location_id = :location_id",
            location_id=customer_location_id,
        )
        exists = cursor.fetchone() is not None
    if not exists:
        raise MatchingLocationNotFoundError(
            f"Customer location ID {customer_location_id} does not exist."
        )


def _get_product_name(connection: oracledb.Connection, product_id: int) -> str:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT product_name FROM products WHERE product_id = :product_id",
            product_id=product_id,
        )
        row = cursor.fetchone()
    if row is None:
        raise MatchingProductNotFoundError(f"Product ID {product_id} does not exist.")
    return str(row[0])


def build_candidates_for_line(
    line: MultiItemOrderLine,
    options: Sequence[EligibleOption],
    routes: Mapping[int, RouteResult | None],
) -> list[MatchingCandidate]:
    """Build and score bipartite edges for one line without database access."""

    routable = [
        (option, routes.get(option.warehouse_id))
        for option in options
        if routes.get(option.warehouse_id) is not None
    ]
    score_inputs = [
        {
            "price": option.price,
            "rating": option.rating,
            "stock": float(option.stock),
            "shipping_cost": route.total_shipping_cost,
        }
        for option, route in routable
    ]
    scores = score_fulfillment_options(score_inputs)
    return [
        MatchingCandidate(
            line_id=line.line_id,
            product_id=line.product_id,
            product_name=line.product_name or option.product_name,
            quantity=line.quantity,
            vendor_id=option.vendor_id,
            vendor_name=option.vendor_name,
            warehouse_id=option.warehouse_id,
            warehouse_name=option.warehouse_name,
            warehouse_location_id=option.warehouse_location_id,
            available_stock=option.stock,
            unit_price=option.price,
            rating=option.rating,
            product_cost=round(option.price * line.quantity, 2),
            route=route,
            score=score,
        )
        for (option, route), score in zip(routable, scores, strict=True)
    ]


def _candidate_sort_key(candidate: MatchingCandidate) -> tuple[float, float, float, float, int, int]:
    return (
        candidate.product_cost,
        candidate.shipping_cost,
        -candidate.rating,
        candidate.unit_price,
        candidate.vendor_id,
        candidate.warehouse_id,
    )


def solve_capacity_aware_assignment(
    lines: Sequence[MultiItemOrderLine],
    candidates: Sequence[MatchingCandidate],
) -> MultiItemMatchingResult:
    """Solve the small-order fixed-charge bipartite assignment exactly.

    Every line is assigned to one candidate edge.  A facility can accept many
    lines, but the sum for any (warehouse, product) cannot exceed its stock.
    The exact search charges a route cost only when a facility is first used.
    """

    line_candidates: dict[int, list[MatchingCandidate]] = {line.line_id: [] for line in lines}
    for candidate in candidates:
        if candidate.line_id in line_candidates:
            line_candidates[candidate.line_id].append(candidate)

    missing = [line for line in lines if not line_candidates[line.line_id]]
    if missing:
        names = ", ".join(str(line.product_id) for line in missing)
        return MultiItemMatchingResult(
            tuple(lines), tuple(candidates), (), 0.0, 0.0, 0.0, (), 0, 0,
            f"No feasible fulfillment candidate for product ID(s): {names}.",
        )

    ordered_lines = sorted(lines, key=lambda line: (len(line_candidates[line.line_id]), line.line_id))
    for line in ordered_lines:
        line_candidates[line.line_id].sort(key=_candidate_sort_key)

    min_remaining_product_cost = [0.0] * (len(ordered_lines) + 1)
    for index in range(len(ordered_lines) - 1, -1, -1):
        line = ordered_lines[index]
        min_remaining_product_cost[index] = (
            min_remaining_product_cost[index + 1]
            + min(candidate.product_cost for candidate in line_candidates[line.line_id])
        )

    best: tuple[tuple[float, int, tuple[tuple[int, int, int], ...]], list[MatchingCandidate], set[tuple[int, int]]] | None = None

    def search(
        index: int,
        selected: list[MatchingCandidate],
        used_inventory: dict[tuple[int, int], int],
        facilities: set[tuple[int, int]],
        product_cost: float,
        shipping_cost: float,
    ) -> None:
        nonlocal best
        if best is not None and product_cost + shipping_cost + min_remaining_product_cost[index] > best[0][0]:
            return
        if index == len(ordered_lines):
            signature = tuple(
                sorted((candidate.line_id, candidate.vendor_id, candidate.warehouse_id) for candidate in selected)
            )
            objective = (round(product_cost + shipping_cost, 2), len(facilities), signature)
            if best is None or objective < best[0]:
                best = (objective, list(selected), set(facilities))
            return

        line = ordered_lines[index]
        for candidate in line_candidates[line.line_id]:
            inventory_key = candidate.inventory_key
            next_used = used_inventory.get(inventory_key, 0) + line.quantity
            if next_used > candidate.available_stock:
                continue
            facility_is_new = candidate.facility_key not in facilities
            selected.append(candidate)
            used_inventory[inventory_key] = next_used
            if facility_is_new:
                facilities.add(candidate.facility_key)
            search(
                index + 1,
                selected,
                used_inventory,
                facilities,
                product_cost + candidate.product_cost,
                shipping_cost + (candidate.shipping_cost if facility_is_new else 0.0),
            )
            if facility_is_new:
                facilities.remove(candidate.facility_key)
            if next_used == line.quantity:
                del used_inventory[inventory_key]
            else:
                used_inventory[inventory_key] -= line.quantity
            selected.pop()

    search(0, [], {}, set(), 0.0, 0.0)
    if best is None:
        return MultiItemMatchingResult(
            tuple(lines), tuple(candidates), (), 0.0, 0.0, 0.0, (), 0, 0,
            "No feasible capacity-aware assignment exists for the requested quantities.",
        )

    _, selected_candidates, facilities = best
    selected_by_line = {candidate.line_id: candidate for candidate in selected_candidates}
    assignments: list[MatchingAssignment] = []
    for line in lines:
        candidate = selected_by_line[line.line_id]
        shared_lines = sum(
            1 for selected in selected_candidates if selected.facility_key == candidate.facility_key
        )
        reason = (
            "Selected by minimum-cost capacity-aware bipartite assignment; "
            f"unit price Rs.{candidate.unit_price:,.2f}, route cost Rs.{candidate.shipping_cost:,.2f}, "
            f"facility serves {shared_lines} order line(s)."
        )
        assignments.append(MatchingAssignment(line, candidate, line.quantity, reason))

    total_product_cost = round(sum(candidate.product_cost for candidate in selected_candidates), 2)
    facility_shipping = {
        candidate.facility_key: candidate.shipping_cost for candidate in selected_candidates
    }
    total_shipping_cost = round(sum(facility_shipping.values()), 2)
    centers = tuple(sorted(facilities))
    return MultiItemMatchingResult(
        tuple(lines), tuple(candidates), tuple(assignments), total_product_cost,
        total_shipping_cost, round(total_product_cost + total_shipping_cost, 2), centers,
        max(0, len(centers) - 1), 0,
    )


def recommend_multi_item_fulfillment(
    items: Sequence[Mapping[str, int]],
    customer_location_id: int,
    *,
    bidirectional_routes: bool = True,
    connection: oracledb.Connection | None = None,
) -> MultiItemMatchingResult:
    """Build Oracle-backed candidate edges, then plan without any writes."""

    lines = normalize_order_items(items)
    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        _validate_location(active_connection, customer_location_id)
        graph = load_route_graph(active_connection, bidirectional=bidirectional_routes)
        all_candidates: list[MatchingCandidate] = []
        named_lines: list[MultiItemOrderLine] = []
        for line in lines:
            product_name = _get_product_name(active_connection, line.product_id)
            named_line = MultiItemOrderLine(
                line.line_id, line.product_id, line.quantity, product_name
            )
            named_lines.append(named_line)
            options = find_eligible_vendor_warehouse_options(
                active_connection, line.product_id, line.quantity
            )
            routes = {
                option.warehouse_id: graph.shortest_shipping_route(
                    option.warehouse_location_id, customer_location_id
                )
                for option in options
            }
            all_candidates.extend(build_candidates_for_line(named_line, options, routes))
        return solve_capacity_aware_assignment(named_lines, all_candidates)
    finally:
        if owns_connection:
            active_connection.close()
