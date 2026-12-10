"""Transactional single-item order placement for CrownHaul."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from typing import Callable

import oracledb

from .db import get_connection
from .fulfillment import (
    FulfillmentOption,
    FulfillmentRecommendation,
    recommend_fulfillment,
    validate_quantity,
)


VALID_PAYMENT_METHODS = frozenset({"UPI", "CARD", "NET_BANKING", "COD"})
# Generated keys come from Oracle sequences (CrownHaul_advanced_oracle21c.sql).
# Sequences hand out unique values without locking any table, so concurrent
# orders only ever wait on the inventory rows they actually share.  A rolled
# back order leaves a gap in the numbering, which is expected.
ID_SEQUENCES = {
    "order_id": "orders_seq",
    "order_item_id": "order_items_seq",
    "payment_id": "payments_seq",
    "fulfillment_id": "fulfillment_seq",
    "shipment_id": "shipments_seq",
}


class UserNotEligibleError(ValueError):
    """Raised when the supplied user is absent or not a customer."""


class InventoryUnavailableError(RuntimeError):
    """Raised if locked inventory cannot fulfill the requested quantity."""


class OrderNotFoundError(ValueError):
    """Raised when an order ID does not exist."""


class FulfillmentSelectionError(ValueError):
    """Raised when a customer-selected option is not currently feasible."""


@dataclass(frozen=True)
class OrderHistoryEntry:
    """Read-only order summary used by the customer order-history view."""

    order_id: int
    order_date: str
    product_name: str
    quantity: int
    total_amount: float
    status: str
    vendor_name: str | None
    warehouse_name: str | None
    shipment_status: str | None
    tracking_number: str | None


@dataclass(frozen=True)
class OrderTotals:
    product_amount: float
    shipping_cost: float
    total_amount: float


@dataclass(frozen=True)
class ShipmentInfo:
    shipment_id: int
    tracking_number: str
    status: str
    estimated_days: int


@dataclass(frozen=True)
class OrderPlacementResult:
    status: str
    message: str
    order_id: int | None = None
    product_name: str | None = None
    quantity: int | None = None
    vendor_name: str | None = None
    warehouse_name: str | None = None
    product_amount: float | None = None
    shipping_cost: float | None = None
    total_amount: float | None = None
    shipment: ShipmentInfo | None = None

    @property
    def is_successful(self) -> bool:
        return self.status == "COMMITTED"


def validate_payment_method(payment_method: str) -> str:
    """Return a canonical supported payment method for simulated payments."""

    normalized = payment_method.upper().strip()
    if normalized not in VALID_PAYMENT_METHODS:
        supported = ", ".join(sorted(VALID_PAYMENT_METHODS))
        raise ValueError(f"Unsupported payment method '{payment_method}'. Use: {supported}.")
    return normalized


def calculate_order_totals(
    *, unit_price: float, quantity: int, shipping_cost: float
) -> OrderTotals:
    """Calculate the persisted item subtotal and order total."""

    validate_quantity(quantity)
    if unit_price < 0 or shipping_cost < 0:
        raise ValueError("Product price and shipping cost cannot be negative.")
    product_amount = round(unit_price * quantity, 2)
    return OrderTotals(
        product_amount=product_amount,
        shipping_cost=round(shipping_cost, 2),
        total_amount=round(product_amount + shipping_cost, 2),
    )


def estimate_delivery_days(travel_time_min: int) -> int:
    """Convert route duration to a minimum one-day prototype delivery estimate."""

    return max(1, ceil(max(0, travel_time_min) / (24 * 60)))


def build_tracking_number(shipment_id: int, order_id: int) -> str:
    """Build a deterministic unique tracking reference within this schema."""

    return f"CH-{order_id:010d}-{shipment_id:010d}"


def _validate_user(connection: oracledb.Connection, user_id: int) -> None:
    """Validate using the only available user-state fields in the current schema."""

    with connection.cursor() as cursor:
        cursor.execute("SELECT role FROM users WHERE user_id = :user_id", user_id=user_id)
        row = cursor.fetchone()
    if row is None:
        raise UserNotEligibleError(f"User ID {user_id} does not exist.")
    if row[0] != "CUSTOMER":
        raise UserNotEligibleError(f"User ID {user_id} is not a customer account.")


def _lock_inventory_and_recheck(
    connection: oracledb.Connection, *, warehouse_id: int, product_id: int, quantity: int
) -> int:
    """Lock the selected inventory row and confirm enough stock remains."""

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT inventory_id, quantity
            FROM inventory
            WHERE warehouse_id = :warehouse_id
              AND product_id = :product_id
            FOR UPDATE
            """,
            warehouse_id=warehouse_id,
            product_id=product_id,
        )
        row = cursor.fetchone()
    if row is None or int(row[1]) < quantity:
        raise InventoryUnavailableError(
            "Inventory changed after recommendation; no order was created."
        )
    return int(row[0])


def next_ids(connection: oracledb.Connection, column_name: str, count: int = 1) -> list[int]:
    """Draw ``count`` new keys for ``column_name`` from its Oracle sequence."""

    sequence = ID_SEQUENCES[column_name]  # fixed allow-list, never user input
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {sequence}.NEXTVAL FROM dual CONNECT BY LEVEL <= :count", count=count
        )
        values = [int(row[0]) for row in cursor.fetchall()]
    if len(values) != count:
        raise RuntimeError(f"Sequence {sequence} returned {len(values)} value(s), expected {count}.")
    return values


def _allocate_ids(connection: oracledb.Connection) -> dict[str, int]:
    return {column_name: next_ids(connection, column_name)[0] for column_name in ID_SEQUENCES}


def _decrease_inventory(
    connection: oracledb.Connection, *, inventory_id: int, quantity: int
) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            UPDATE inventory
            SET quantity = quantity - :quantity
            WHERE inventory_id = :inventory_id
              AND quantity >= :quantity
            """,
            inventory_id=inventory_id,
            quantity=quantity,
        )
        if cursor.rowcount != 1:
            raise InventoryUnavailableError(
                "Inventory changed while placing the order; transaction rolled back."
            )


def _insert_order_records(
    connection: oracledb.Connection,
    *,
    ids: dict[str, int],
    user_id: int,
    product_id: int,
    quantity: int,
    customer_location_id: int,
    payment_method: str,
    selected: FulfillmentOption,
    totals: OrderTotals,
) -> ShipmentInfo:
    option = selected.eligible_option
    estimated_days = estimate_delivery_days(selected.route.total_travel_time_min)
    tracking_number = build_tracking_number(ids["shipment_id"], ids["order_id"])
    transaction_ref = f"SIM-{ids['order_id']:010d}-{ids['payment_id']:010d}"

    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO orders (order_id, user_id, order_date, total_amount, order_status)
            VALUES (:order_id, :user_id, SYSTIMESTAMP, :total_amount, 'PLACED')
            """,
            order_id=ids["order_id"],
            user_id=user_id,
            total_amount=totals.total_amount,
        )
        cursor.execute(
            """
            INSERT INTO order_items
                (order_item_id, order_id, product_id, quantity, unit_price, subtotal)
            VALUES (:order_item_id, :order_id, :product_id, :quantity, :unit_price, :subtotal)
            """,
            order_item_id=ids["order_item_id"],
            order_id=ids["order_id"],
            product_id=product_id,
            quantity=quantity,
            unit_price=option.price,
            subtotal=totals.product_amount,
        )
        cursor.execute(
            """
            INSERT INTO payments
                (payment_id, order_id, payment_method, amount, payment_date,
                 payment_status, transaction_ref)
            VALUES (:payment_id, :order_id, :payment_method, :amount, SYSTIMESTAMP,
                    'SUCCESS', :transaction_ref)
            """,
            payment_id=ids["payment_id"],
            order_id=ids["order_id"],
            payment_method=payment_method,
            amount=totals.total_amount,
            transaction_ref=transaction_ref,
        )
        cursor.execute(
            """
            INSERT INTO fulfillment
                (fulfillment_id, order_item_id, vendor_id, warehouse_id,
                 quantity_allocated, shipping_cost, estimated_days, fulfillment_status)
            VALUES (:fulfillment_id, :order_item_id, :vendor_id, :warehouse_id,
                    :quantity, :shipping_cost, :estimated_days, 'ALLOCATED')
            """,
            fulfillment_id=ids["fulfillment_id"],
            order_item_id=ids["order_item_id"],
            vendor_id=option.vendor_id,
            warehouse_id=option.warehouse_id,
            quantity=quantity,
            shipping_cost=totals.shipping_cost,
            estimated_days=estimated_days,
        )
        cursor.execute(
            """
            INSERT INTO shipments
                (shipment_id, order_id, warehouse_id, destination_location_id,
                 shipping_cost, estimated_delivery_date, tracking_number, shipment_status)
            VALUES (:shipment_id, :order_id, :warehouse_id, :customer_location_id,
                    :shipping_cost, TRUNC(SYSDATE) + :estimated_days,
                    :tracking_number, 'CREATED')
            """,
            shipment_id=ids["shipment_id"],
            order_id=ids["order_id"],
            warehouse_id=option.warehouse_id,
            customer_location_id=customer_location_id,
            shipping_cost=totals.shipping_cost,
            estimated_days=estimated_days,
            tracking_number=tracking_number,
        )

    return ShipmentInfo(
        shipment_id=ids["shipment_id"],
        tracking_number=tracking_number,
        status="CREATED",
        estimated_days=estimated_days,
    )


RecommendationService = Callable[..., FulfillmentRecommendation]


def select_fulfillment_option(
    recommendation: FulfillmentRecommendation,
    *,
    selected_vendor_id: int | None = None,
    selected_warehouse_id: int | None = None,
) -> FulfillmentOption:
    """Return the recommended option or a customer choice from this result.

    A submitted choice is never trusted by itself: it must match an option the
    current recommendation has already validated for stock, vendor/listing
    status, warehouse ownership, and routing.
    """

    if not recommendation.is_feasible:
        raise FulfillmentSelectionError(
            recommendation.message or "No feasible fulfillment option."
        )
    if selected_vendor_id is None and selected_warehouse_id is None:
        selected = recommendation.recommended_option
        assert selected is not None
        return selected
    if selected_vendor_id is None or selected_warehouse_id is None:
        raise FulfillmentSelectionError(
            "A customer fulfillment selection must include both vendor and warehouse."
        )
    for option in recommendation.options:
        eligible = option.eligible_option
        if (
            eligible.vendor_id == selected_vendor_id
            and eligible.warehouse_id == selected_warehouse_id
        ):
            return option
    raise FulfillmentSelectionError(
        "The selected vendor and warehouse are no longer a feasible fulfillment option."
    )


def place_order(
    user_id: int,
    product_id: int,
    quantity: int,
    customer_location_id: int,
    payment_method: str,
    *,
    selected_vendor_id: int | None = None,
    selected_warehouse_id: int | None = None,
    connection: oracledb.Connection | None = None,
    recommendation_service: RecommendationService = recommend_fulfillment,
) -> OrderPlacementResult:
    """Place one fully fulfilled product order in one Oracle transaction.

    Oracle starts the transaction at the first lock/write.  Any error rolls
    back the inventory update and all five dependent inserts together.
    """

    validate_quantity(quantity)
    normalized_payment_method = validate_payment_method(payment_method)
    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        _validate_user(active_connection, user_id)
        recommendation = recommendation_service(
            product_id,
            customer_location_id,
            quantity,
            connection=active_connection,
        )
        if not recommendation.is_feasible:
            return OrderPlacementResult(
                status="FAILED",
                message=recommendation.message or "No feasible fulfillment option.",
                product_name=recommendation.product_name,
                quantity=quantity,
            )

        selected = select_fulfillment_option(
            recommendation,
            selected_vendor_id=selected_vendor_id,
            selected_warehouse_id=selected_warehouse_id,
        )
        inventory_id = _lock_inventory_and_recheck(
            active_connection,
            warehouse_id=selected.eligible_option.warehouse_id,
            product_id=product_id,
            quantity=quantity,
        )
        totals = calculate_order_totals(
            unit_price=selected.eligible_option.price,
            quantity=quantity,
            shipping_cost=selected.shipping_cost,
        )
        ids = _allocate_ids(active_connection)
        _decrease_inventory(active_connection, inventory_id=inventory_id, quantity=quantity)
        shipment = _insert_order_records(
            active_connection,
            ids=ids,
            user_id=user_id,
            product_id=product_id,
            quantity=quantity,
            customer_location_id=customer_location_id,
            payment_method=normalized_payment_method,
            selected=selected,
            totals=totals,
        )
        active_connection.commit()
        return OrderPlacementResult(
            status="COMMITTED",
            message="Order placed and committed successfully.",
            order_id=ids["order_id"],
            product_name=recommendation.product_name,
            quantity=quantity,
            vendor_name=selected.eligible_option.vendor_name,
            warehouse_name=selected.eligible_option.warehouse_name,
            product_amount=totals.product_amount,
            shipping_cost=totals.shipping_cost,
            total_amount=totals.total_amount,
            shipment=shipment,
        )
    except Exception:
        active_connection.rollback()
        raise
    finally:
        if owns_connection:
            active_connection.close()


def _api_value(value: object) -> object:
    return value.isoformat() if hasattr(value, "isoformat") else value


def get_user_order_history(
    user_id: int, *, connection: oracledb.Connection | None = None
) -> list[OrderHistoryEntry]:
    """Return a customer's orders without changing any Oracle state."""

    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        _validate_user(active_connection, user_id)
        with active_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT o.order_id, o.order_date, p.product_name, oi.quantity,
                       o.total_amount, o.order_status, v.vendor_name, w.warehouse_name,
                       s.shipment_status, s.tracking_number
                FROM orders o
                JOIN order_items oi ON oi.order_id = o.order_id
                JOIN products p ON p.product_id = oi.product_id
                LEFT JOIN fulfillment f ON f.order_item_id = oi.order_item_id
                LEFT JOIN vendors v ON v.vendor_id = f.vendor_id
                LEFT JOIN warehouses w ON w.warehouse_id = f.warehouse_id
                LEFT JOIN shipments s ON s.order_id = o.order_id AND s.warehouse_id = f.warehouse_id
                WHERE o.user_id = :user_id
                ORDER BY o.order_date DESC, o.order_id DESC, oi.order_item_id
                """,
                user_id=user_id,
            )
            return [
                OrderHistoryEntry(
                    order_id=int(row[0]), order_date=str(_api_value(row[1])),
                    product_name=str(row[2]), quantity=int(row[3]),
                    total_amount=float(row[4]), status=str(row[5]),
                    vendor_name=None if row[6] is None else str(row[6]),
                    warehouse_name=None if row[7] is None else str(row[7]),
                    shipment_status=None if row[8] is None else str(row[8]),
                    tracking_number=None if row[9] is None else str(row[9]),
                )
                for row in cursor
            ]
    finally:
        if owns_connection:
            active_connection.close()


def get_order_details(
    order_id: int, user_id: int | None, *, connection: oracledb.Connection | None = None
) -> dict[str, object]:
    """Return an order's details; with ``user_id``, only if it belongs to that customer."""

    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        with active_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT o.order_id, o.user_id, o.order_date, o.total_amount, o.order_status
                FROM orders o WHERE o.order_id = :order_id
                 AND (:user_id IS NULL OR o.user_id = :user_id)
                """,
                order_id=order_id,
                user_id=user_id,
            )
            order_row = cursor.fetchone()
            if order_row is None:
                raise OrderNotFoundError(
                    f"Order ID {order_id} was not found for the current user."
                )
            cursor.execute(
                """
                SELECT oi.order_item_id, oi.product_id, p.product_name, oi.quantity,
                       oi.unit_price, oi.subtotal
                FROM order_items oi JOIN products p ON p.product_id = oi.product_id
                WHERE oi.order_id = :order_id ORDER BY oi.order_item_id
                """,
                order_id=order_id,
            )
            items = [
                {"order_item_id": int(r[0]), "product_id": int(r[1]), "product_name": r[2],
                 "quantity": int(r[3]), "unit_price": float(r[4]), "subtotal": float(r[5])}
                for r in cursor
            ]
            cursor.execute(
                """SELECT payment_id, payment_method, amount, payment_date, payment_status, transaction_ref
                     FROM payments WHERE order_id = :order_id""",
                order_id=order_id,
            )
            payment_row = cursor.fetchone()
            cursor.execute(
                """
                SELECT f.fulfillment_id, f.order_item_id, v.vendor_name, w.warehouse_name,
                       f.quantity_allocated, f.shipping_cost, f.estimated_days, f.fulfillment_status
                FROM fulfillment f
                JOIN vendors v ON v.vendor_id = f.vendor_id
                JOIN warehouses w ON w.warehouse_id = f.warehouse_id
                JOIN order_items oi ON oi.order_item_id = f.order_item_id
                WHERE oi.order_id = :order_id ORDER BY f.fulfillment_id
                """,
                order_id=order_id,
            )
            fulfillment = [
                {"fulfillment_id": int(r[0]), "order_item_id": int(r[1]), "vendor_name": r[2],
                 "warehouse_name": r[3], "quantity_allocated": int(r[4]),
                 "shipping_cost": float(r[5]), "estimated_days": int(r[6]), "status": r[7]}
                for r in cursor
            ]
            cursor.execute(
                """
                SELECT shipment_id, warehouse_id, destination_location_id, shipping_cost,
                       estimated_delivery_date, tracking_number, shipment_status
                FROM shipments WHERE order_id = :order_id ORDER BY shipment_id
                """,
                order_id=order_id,
            )
            shipments = [
                {"shipment_id": int(r[0]), "warehouse_id": int(r[1]), "destination_location_id": int(r[2]),
                 "shipping_cost": float(r[3]), "estimated_delivery_date": _api_value(r[4]),
                 "tracking_number": r[5], "status": r[6]}
                for r in cursor
            ]
        return {
            "order": {"order_id": int(order_row[0]), "user_id": int(order_row[1]),
                      "order_date": _api_value(order_row[2]), "total_amount": float(order_row[3]),
                      "status": order_row[4]},
            "items": items,
            "payment": None if payment_row is None else {
                "payment_id": int(payment_row[0]), "payment_method": payment_row[1],
                "amount": float(payment_row[2]), "payment_date": _api_value(payment_row[3]),
                "status": payment_row[4], "transaction_ref": payment_row[5],
            },
            "fulfillment": fulfillment,
            "shipments": shipments,
        }
    finally:
        if owns_connection:
            active_connection.close()
