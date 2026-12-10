"""Transactional multi-item ("split order") placement.

A cart is planned with the capacity-aware multi-item matcher, which may split
it across several vendor warehouses.  The whole cart is then committed as ONE
Oracle transaction: one order, one payment, an order item and a fulfillment
row per line, and one shipment per warehouse used.  Either everything is
written or nothing is.

Concurrency
-----------
Every inventory row the plan touches is locked with ``SELECT ... FOR UPDATE``
in a single global order, sorted by (warehouse_id, product_id), before any
write.  Because every transaction acquires row locks in the same order, two
carts that share stock can never deadlock: the later one simply waits for the
earlier one to commit, then re-reads the committed quantity.  The ID tables
are locked only after all inventory locks are held, the same order the
single-item path in ``app.orders`` uses.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, Mapping, Sequence

import oracledb

from .db import get_connection
from .matching import MultiItemMatchingResult, recommend_multi_item_fulfillment
from .orders import (
    InventoryUnavailableError,
    _lock_id_tables,
    _next_id,
    _validate_user,
    build_tracking_number,
    estimate_delivery_days,
    validate_payment_method,
)

MultiItemPlanner = Callable[..., MultiItemMatchingResult]


@dataclass(frozen=True)
class PlacedLine:
    order_item_id: int
    product_id: int
    product_name: str
    quantity: int
    unit_price: float
    subtotal: float
    vendor_name: str
    warehouse_id: int
    warehouse_name: str


@dataclass(frozen=True)
class PlacedShipment:
    shipment_id: int
    warehouse_id: int
    warehouse_name: str
    shipping_cost: float
    estimated_days: int
    tracking_number: str
    status: str


@dataclass(frozen=True)
class MultiItemOrderResult:
    status: str
    message: str
    order_id: int | None = None
    lines: tuple[PlacedLine, ...] = ()
    shipments: tuple[PlacedShipment, ...] = ()
    product_amount: float | None = None
    shipping_cost: float | None = None
    total_amount: float | None = None

    @property
    def is_successful(self) -> bool:
        return self.status == "COMMITTED"


def inventory_lock_order(plan: MultiItemMatchingResult) -> list[tuple[int, int, int]]:
    """Return (warehouse_id, product_id, total_quantity) in global lock order.

    Lines for the same product from the same warehouse are summed, so stock
    is checked once against the cart's full demand on that row.
    """

    demand: dict[tuple[int, int], int] = defaultdict(int)
    for assignment in plan.assignments:
        candidate = assignment.candidate
        demand[(candidate.warehouse_id, candidate.product_id)] += assignment.allocated_quantity
    return [(wh, product, qty) for (wh, product), qty in sorted(demand.items())]


def _lock_inventory_rows(
    connection: oracledb.Connection, demand: Sequence[tuple[int, int, int]]
) -> dict[tuple[int, int], int]:
    """Lock every needed inventory row in global order and recheck stock."""

    inventory_ids: dict[tuple[int, int], int] = {}
    with connection.cursor() as cursor:
        for warehouse_id, product_id, quantity in demand:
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
                    "Stock changed after the cart was optimized; no order was created. "
                    "Please re-optimize the cart."
                )
            inventory_ids[(warehouse_id, product_id)] = int(row[0])
    return inventory_ids


def place_multi_item_order(
    user_id: int,
    items: Sequence[Mapping[str, int]],
    customer_location_id: int,
    payment_method: str,
    *,
    connection: oracledb.Connection | None = None,
    planner: MultiItemPlanner = recommend_multi_item_fulfillment,
) -> MultiItemOrderResult:
    """Plan a cart and commit it as one order in one Oracle transaction."""

    normalized_payment_method = validate_payment_method(payment_method)
    owns_connection = connection is None
    active = connection or get_connection()
    try:
        _validate_user(active, user_id)
        plan = planner(items, customer_location_id, connection=active)
        if not plan.is_feasible:
            return MultiItemOrderResult(
                status="FAILED", message=plan.message or "No feasible fulfillment plan for this cart."
            )

        demand = inventory_lock_order(plan)
        inventory_ids = _lock_inventory_rows(active, demand)

        _lock_id_tables(active)
        order_id = _next_id(active, "orders", "order_id")
        first_item_id = _next_id(active, "order_items", "order_item_id")
        payment_id = _next_id(active, "payments", "payment_id")
        first_fulfillment_id = _next_id(active, "fulfillment", "fulfillment_id")
        first_shipment_id = _next_id(active, "shipments", "shipment_id")

        assignments = sorted(plan.assignments, key=lambda a: a.line.line_id)
        warehouse_order = sorted({a.candidate.warehouse_id for a in assignments})
        shipment_id_of = {wh: first_shipment_id + i for i, wh in enumerate(warehouse_order)}

        lines: list[PlacedLine] = []
        shipments: dict[int, PlacedShipment] = {}
        product_amount = 0.0
        for index, assignment in enumerate(assignments):
            candidate = assignment.candidate
            quantity = assignment.allocated_quantity
            subtotal = round(candidate.unit_price * quantity, 2)
            product_amount = round(product_amount + subtotal, 2)
            lines.append(PlacedLine(
                order_item_id=first_item_id + index, product_id=candidate.product_id,
                product_name=candidate.product_name, quantity=quantity,
                unit_price=candidate.unit_price, subtotal=subtotal,
                vendor_name=candidate.vendor_name, warehouse_id=candidate.warehouse_id,
                warehouse_name=candidate.warehouse_name,
            ))
            days = estimate_delivery_days(candidate.route.total_travel_time_min)
            existing = shipments.get(candidate.warehouse_id)
            if existing is None:
                shipment_id = shipment_id_of[candidate.warehouse_id]
                shipments[candidate.warehouse_id] = PlacedShipment(
                    shipment_id=shipment_id, warehouse_id=candidate.warehouse_id,
                    warehouse_name=candidate.warehouse_name,
                    shipping_cost=round(candidate.shipping_cost, 2), estimated_days=days,
                    tracking_number=build_tracking_number(shipment_id, order_id), status="CREATED",
                )
            elif days > existing.estimated_days:
                shipments[candidate.warehouse_id] = PlacedShipment(
                    **{**existing.__dict__, "estimated_days": days}
                )

        shipping_cost = round(sum(s.shipping_cost for s in shipments.values()), 2)
        total_amount = round(product_amount + shipping_cost, 2)

        with active.cursor() as cursor:
            for warehouse_id, product_id, quantity in demand:
                cursor.execute(
                    """
                    UPDATE inventory
                    SET quantity = quantity - :quantity
                    WHERE inventory_id = :inventory_id
                      AND quantity >= :quantity
                    """,
                    inventory_id=inventory_ids[(warehouse_id, product_id)],
                    quantity=quantity,
                )
                if cursor.rowcount != 1:
                    raise InventoryUnavailableError(
                        "Inventory changed while placing the order; transaction rolled back."
                    )
            cursor.execute(
                """
                INSERT INTO orders (order_id, user_id, order_date, total_amount, order_status)
                VALUES (:order_id, :user_id, SYSTIMESTAMP, :total_amount, 'PLACED')
                """,
                order_id=order_id, user_id=user_id, total_amount=total_amount,
            )
            charged: set[int] = set()
            for index, line in enumerate(lines):
                cursor.execute(
                    """
                    INSERT INTO order_items
                        (order_item_id, order_id, product_id, quantity, unit_price, subtotal)
                    VALUES (:order_item_id, :order_id, :product_id, :quantity, :unit_price, :subtotal)
                    """,
                    order_item_id=line.order_item_id, order_id=order_id, product_id=line.product_id,
                    quantity=line.quantity, unit_price=line.unit_price, subtotal=line.subtotal,
                )
                shipment = shipments[line.warehouse_id]
                first_for_warehouse = line.warehouse_id not in charged
                charged.add(line.warehouse_id)
                cursor.execute(
                    """
                    INSERT INTO fulfillment
                        (fulfillment_id, order_item_id, vendor_id, warehouse_id,
                         quantity_allocated, shipping_cost, estimated_days, fulfillment_status)
                    VALUES (:fulfillment_id, :order_item_id, :vendor_id, :warehouse_id,
                            :quantity, :shipping_cost, :estimated_days, 'ALLOCATED')
                    """,
                    fulfillment_id=first_fulfillment_id + index, order_item_id=line.order_item_id,
                    vendor_id=assignments[index].candidate.vendor_id, warehouse_id=line.warehouse_id,
                    quantity=line.quantity,
                    shipping_cost=shipment.shipping_cost if first_for_warehouse else 0,
                    estimated_days=shipment.estimated_days,
                )
            cursor.execute(
                """
                INSERT INTO payments
                    (payment_id, order_id, payment_method, amount, payment_date,
                     payment_status, transaction_ref)
                VALUES (:payment_id, :order_id, :payment_method, :amount, SYSTIMESTAMP,
                        'SUCCESS', :transaction_ref)
                """,
                payment_id=payment_id, order_id=order_id, payment_method=normalized_payment_method,
                amount=total_amount, transaction_ref=f"SIM-{order_id:010d}-{payment_id:010d}",
            )
            for warehouse_id in warehouse_order:
                shipment = shipments[warehouse_id]
                cursor.execute(
                    """
                    INSERT INTO shipments
                        (shipment_id, order_id, warehouse_id, destination_location_id,
                         shipping_cost, estimated_delivery_date, tracking_number, shipment_status)
                    VALUES (:shipment_id, :order_id, :warehouse_id, :destination_location_id,
                            :shipping_cost, TRUNC(SYSDATE) + :estimated_days,
                            :tracking_number, 'CREATED')
                    """,
                    shipment_id=shipment.shipment_id, order_id=order_id, warehouse_id=warehouse_id,
                    destination_location_id=customer_location_id, shipping_cost=shipment.shipping_cost,
                    estimated_days=shipment.estimated_days, tracking_number=shipment.tracking_number,
                )

        active.commit()
        return MultiItemOrderResult(
            status="COMMITTED",
            message=f"Order placed: {len(lines)} item(s) from {len(shipments)} warehouse(s).",
            order_id=order_id, lines=tuple(lines),
            shipments=tuple(shipments[wh] for wh in warehouse_order),
            product_amount=product_amount, shipping_cost=shipping_cost, total_amount=total_amount,
        )
    except Exception:
        active.rollback()
        raise
    finally:
        if owns_connection:
            active.close()
