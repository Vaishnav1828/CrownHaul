"""Vendor/warehouse eligibility and fulfillment recommendation service."""

from __future__ import annotations

from dataclasses import dataclass

import oracledb

from .db import get_connection
from .routing import RouteResult, load_route_graph
from .scoring import ScoreBreakdown, ScoringWeights, score_fulfillment_options


@dataclass(frozen=True)
class EligibleOption:
    product_id: int
    product_name: str
    vendor_id: int
    vendor_name: str
    warehouse_id: int
    warehouse_name: str
    warehouse_location_id: int
    price: float
    rating: float
    stock: int


class ProductNotFoundError(ValueError):
    """Raised when a fulfillment request names a product that does not exist."""


class CustomerLocationNotFoundError(ValueError):
    """Raised when a fulfillment request names a location that does not exist."""


@dataclass(frozen=True)
class FulfillmentOption:
    eligible_option: EligibleOption
    route: RouteResult
    score: ScoreBreakdown

    @property
    def shipping_cost(self) -> float:
        return self.route.total_shipping_cost


@dataclass(frozen=True)
class FulfillmentRecommendation:
    product_id: int
    product_name: str | None
    customer_location_id: int
    quantity: int
    options: tuple[FulfillmentOption, ...]
    message: str | None = None

    @property
    def recommended_option(self) -> FulfillmentOption | None:
        return self.options[0] if self.options else None

    @property
    def is_feasible(self) -> bool:
        return self.recommended_option is not None


ELIGIBLE_OPTIONS_SQL = """
SELECT
    p.product_id,
    p.product_name,
    v.vendor_id,
    v.vendor_name,
    w.warehouse_id,
    w.warehouse_name,
    w.location_id,
    vp.price,
    vp.seller_rating,
    i.quantity
FROM products p
JOIN vendor_products vp
    ON vp.product_id = p.product_id
JOIN vendors v
    ON v.vendor_id = vp.vendor_id
JOIN warehouses w
    ON w.vendor_id = v.vendor_id
JOIN inventory i
    ON i.warehouse_id = w.warehouse_id
   AND i.product_id = p.product_id
WHERE p.product_id = :product_id
  AND v.status = 'ACTIVE'
  AND vp.status = 'ACTIVE'
  AND i.quantity > 0
  AND i.quantity >= :quantity
"""


def validate_quantity(quantity: int) -> None:
    """Reject quantities that cannot represent a fulfillment request."""

    if quantity <= 0:
        raise ValueError("quantity must be greater than zero.")


def filter_options_by_quantity(
    options: list[EligibleOption], quantity: int
) -> list[EligibleOption]:
    """Return options that can supply the entire requested quantity.

    The SQL query enforces this rule in Oracle as well.  Keeping this small
    pure helper makes the business rule independently unit-testable.
    """

    validate_quantity(quantity)
    return [option for option in options if option.stock > 0 and option.stock >= quantity]


def _get_product_name(connection: oracledb.Connection, product_id: int) -> str:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT product_name FROM products WHERE product_id = :product_id",
            product_id=product_id,
        )
        row = cursor.fetchone()
    if row is None:
        raise ProductNotFoundError(f"Product ID {product_id} does not exist.")
    return str(row[0])


def _validate_customer_location(
    connection: oracledb.Connection, customer_location_id: int
) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT 1 FROM locations WHERE location_id = :location_id",
            location_id=customer_location_id,
        )
        exists = cursor.fetchone() is not None
    if not exists:
        raise CustomerLocationNotFoundError(
            f"Customer location ID {customer_location_id} does not exist."
        )


def find_eligible_vendor_warehouse_options(
    connection: oracledb.Connection, product_id: int, quantity: int
) -> list[EligibleOption]:
    """Return active listings with stock at a warehouse owned by that vendor."""

    validate_quantity(quantity)

    with connection.cursor() as cursor:
        cursor.execute(
            ELIGIBLE_OPTIONS_SQL,
            product_id=product_id,
            quantity=quantity,
        )
        options = [
            EligibleOption(
                product_id=int(row[0]),
                product_name=row[1],
                vendor_id=int(row[2]),
                vendor_name=row[3],
                warehouse_id=int(row[4]),
                warehouse_name=row[5],
                warehouse_location_id=int(row[6]),
                price=float(row[7]),
                rating=float(row[8]),
                stock=int(row[9]),
            )
            for row in cursor
        ]
    return filter_options_by_quantity(options, quantity)


def rank_fulfillment_options(
    options: list[FulfillmentOption],
) -> list[FulfillmentOption]:
    """Rank options deterministically using the documented business order."""

    return sorted(
        options,
        key=lambda item: (
            -item.score.final_score,
            item.shipping_cost,
            -item.eligible_option.rating,
            item.eligible_option.price,
            item.eligible_option.vendor_id,
            item.eligible_option.warehouse_id,
        ),
    )


def recommend_fulfillment(
    product_id: int,
    customer_location_id: int,
    quantity: int = 1,
    *,
    weights: ScoringWeights | None = None,
    bidirectional_routes: bool = True,
    connection: oracledb.Connection | None = None,
) -> FulfillmentRecommendation:
    """Rank eligible vendor/warehouse choices and return the best option.

    Candidates without a delivery route are excluded rather than being given a
    synthetic penalty.  By default routes are bidirectional to preserve the
    original smart_fulfillment prototype; callers can opt into directed routes.
    """

    validate_quantity(quantity)
    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        product_name = _get_product_name(active_connection, product_id)
        _validate_customer_location(active_connection, customer_location_id)
        eligible_options = find_eligible_vendor_warehouse_options(
            active_connection, product_id, quantity
        )
        if not eligible_options:
            return FulfillmentRecommendation(
                product_id=product_id,
                product_name=product_name,
                customer_location_id=customer_location_id,
                quantity=quantity,
                options=(),
                message=(
                    "No feasible fulfillment option: no active vendor warehouse "
                    "has enough inventory."
                ),
            )
        graph = load_route_graph(
            active_connection, bidirectional=bidirectional_routes
        )
        routable: list[tuple[EligibleOption, RouteResult]] = []
        for option in eligible_options:
            route = graph.shortest_shipping_route(
                option.warehouse_location_id, customer_location_id
            )
            if route is not None:
                routable.append((option, route))

        if not routable:
            return FulfillmentRecommendation(
                product_id=product_id,
                product_name=product_name,
                customer_location_id=customer_location_id,
                quantity=quantity,
                options=(),
                message=(
                    "No feasible fulfillment option: no eligible warehouse has a "
                    "delivery route to the customer location."
                ),
            )

        score_inputs = [
            {
                "price": option.price,
                "rating": option.rating,
                "stock": float(option.stock),
                "shipping_cost": route.total_shipping_cost,
            }
            for option, route in routable
        ]
        score_breakdowns = score_fulfillment_options(score_inputs, weights=weights)
        scored_options = [
            FulfillmentOption(option, route, score)
            for (option, route), score in zip(routable, score_breakdowns, strict=True)
        ]
        ranked_options = rank_fulfillment_options(scored_options)
        return FulfillmentRecommendation(
            product_id=product_id,
            product_name=product_name,
            customer_location_id=customer_location_id,
            quantity=quantity,
            options=tuple(ranked_options),
        )
    finally:
        if owns_connection:
            active_connection.close()
