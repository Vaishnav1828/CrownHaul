"""Operations and reporting backed by the Oracle views and crownhaul_ops package.

The heavy lifting lives in the database (CrownHaul_advanced_oracle21c.sql):
views and a materialized view for reporting, a PL/SQL package for the
shipment workflow and restocking, and triggers for auditing and reorders.
This module only calls them and maps their errors.
"""

from __future__ import annotations

from typing import Any

import oracledb

from .db import get_connection


class AdminNotFoundError(ValueError):
    """A shipment, inventory row or order does not exist (ORA-20001)."""


class InvalidShipmentTransitionError(ValueError):
    """The requested shipment status change is not allowed (ORA-20002)."""


STOCK_STATUSES = frozenset({"OK", "LOW", "OUT_OF_STOCK"})
REORDER_STATUSES = frozenset({"OPEN", "FULFILLED", "CANCELLED"})
SHIPMENT_STATUSES = frozenset({"IN_TRANSIT", "DELIVERED", "CANCELLED"})


def _rows(cursor: oracledb.Cursor) -> list[dict[str, Any]]:
    columns = [description[0].lower() for description in cursor.description]
    return [
        {column: (value.isoformat() if hasattr(value, "isoformat") else value)
         for column, value in zip(columns, row)}
        for row in cursor
    ]


def _query(sql: str, connection: oracledb.Connection | None = None, **binds: Any) -> list[dict[str, Any]]:
    owns = connection is None
    active = connection or get_connection()
    try:
        with active.cursor() as cursor:
            cursor.execute(sql, **binds)
            return _rows(cursor)
    finally:
        if owns:
            active.close()


def _raise_application_error(error: oracledb.DatabaseError) -> None:
    code = getattr(error.args[0], "code", None)
    message = str(getattr(error.args[0], "message", error)).split("\n")[0]
    message = message.split(": ", 1)[-1]
    if code == 20001:
        raise AdminNotFoundError(message) from error
    if code == 20002:
        raise InvalidShipmentTransitionError(message) from error
    if code == 20003:
        raise ValueError(message) from error
    raise error


def inventory_status(status: str | None = None, *, connection=None) -> list[dict[str, Any]]:
    if status is not None and status not in STOCK_STATUSES:
        raise ValueError(f"status must be one of {', '.join(sorted(STOCK_STATUSES))}.")
    return _query(
        """
        SELECT * FROM v_inventory_status
        WHERE :status IS NULL OR stock_status = :status
        ORDER BY CASE stock_status WHEN 'OUT_OF_STOCK' THEN 0 WHEN 'LOW' THEN 1 ELSE 2 END,
                 quantity, inventory_id
        """,
        connection, status=status,
    )


def reorder_requests(status: str | None = "OPEN", *, connection=None) -> list[dict[str, Any]]:
    if status is not None and status not in REORDER_STATUSES:
        raise ValueError(f"status must be one of {', '.join(sorted(REORDER_STATUSES))}.")
    return _query(
        """
        SELECT r.request_id, r.inventory_id, r.warehouse_id, w.warehouse_name, r.product_id,
               p.product_name, r.quantity_at_request, r.reorder_level, r.suggested_quantity,
               r.status, r.created_at, r.closed_at
        FROM reorder_requests r
        JOIN warehouses w ON w.warehouse_id = r.warehouse_id
        JOIN products p ON p.product_id = r.product_id
        WHERE :status IS NULL OR r.status = :status
        ORDER BY r.created_at DESC, r.request_id DESC
        """,
        connection, status=status,
    )


def restock(inventory_id: int, quantity: int, *, connection=None) -> dict[str, Any]:
    """Add stock via crownhaul_ops.restock; the triggers audit it and close reorders."""

    owns = connection is None
    active = connection or get_connection()
    try:
        with active.cursor() as cursor:
            try:
                cursor.callproc("crownhaul_ops.restock", [inventory_id, quantity])
            except oracledb.DatabaseError as error:
                _raise_application_error(error)
        active.commit()
        return _query("SELECT * FROM v_inventory_status WHERE inventory_id = :i", active, i=inventory_id)[0]
    except Exception:
        active.rollback()
        raise
    finally:
        if owns:
            active.close()


def update_shipment_status(shipment_id: int, status: str, *, connection=None) -> dict[str, Any]:
    """Advance a shipment; the package updates fulfillment and derives the order status."""

    normalized = status.upper().strip()
    if normalized not in SHIPMENT_STATUSES:
        raise ValueError(f"status must be one of {', '.join(sorted(SHIPMENT_STATUSES))}.")
    owns = connection is None
    active = connection or get_connection()
    try:
        with active.cursor() as cursor:
            try:
                cursor.callproc("crownhaul_ops.update_shipment_status", [shipment_id, normalized])
            except oracledb.DatabaseError as error:
                _raise_application_error(error)
        active.commit()
        return _query(
            """
            SELECT s.shipment_id, s.order_id, s.shipment_status, o.order_status
            FROM shipments s JOIN orders o ON o.order_id = s.order_id
            WHERE s.shipment_id = :shipment_id
            """,
            active, shipment_id=shipment_id,
        )[0]
    except Exception:
        active.rollback()
        raise
    finally:
        if owns:
            active.close()


def order_status_history(order_id: int, *, connection=None) -> list[dict[str, Any]]:
    return _query(
        """
        SELECT history_id, order_id, old_status, new_status, changed_at, changed_by
        FROM order_status_history WHERE order_id = :order_id ORDER BY changed_at, history_id
        """,
        connection, order_id=order_id,
    )


def vendor_performance(*, connection=None) -> list[dict[str, Any]]:
    return _query("SELECT * FROM v_vendor_performance ORDER BY revenue_rank, vendor_id", connection)


def monthly_revenue(*, connection=None) -> list[dict[str, Any]]:
    return _query("SELECT * FROM mv_monthly_revenue ORDER BY month_start", connection)


def refresh_reports(*, connection=None) -> None:
    owns = connection is None
    active = connection or get_connection()
    try:
        with active.cursor() as cursor:
            cursor.callproc("crownhaul_ops.refresh_reports")
    finally:
        if owns:
            active.close()
