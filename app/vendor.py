"""Vendor dashboard: a vendor sees and acts on its own warehouses only.

Ownership is checked against warehouses.vendor_id before any change; the
change itself goes through the same crownhaul_ops procedures the admin uses,
so the triggers and status rules apply identically.
"""

from __future__ import annotations

from typing import Any

from . import admin
from .admin import AdminNotFoundError, _query
from .auth import PermissionDeniedError
from .db import get_connection


def dashboard(vendor_id: int, *, connection=None) -> dict[str, Any]:
    owns = connection is None
    active = connection or get_connection()
    try:
        performance = _query("SELECT * FROM v_vendor_performance WHERE vendor_id = :v", active, v=vendor_id)
        if not performance:
            raise AdminNotFoundError(f"Vendor {vendor_id} does not exist.")
        # The most urgent shipments of EACH status, so in-transit ones are never
        # hidden behind a long list of shipments waiting to leave.
        queue = _query(
            """
            SELECT * FROM (
            SELECT s.shipment_id, s.order_id, o.order_date, s.shipment_status, s.estimated_delivery_date,
                   s.shipping_cost, w.warehouse_name, l.city AS destination_city,
                   (SELECT LISTAGG(p.product_name || ' x' || oi.quantity, ', ')
                           WITHIN GROUP (ORDER BY oi.order_item_id)
                      FROM fulfillment f
                      JOIN order_items oi ON oi.order_item_id = f.order_item_id
                      JOIN products p ON p.product_id = oi.product_id
                     WHERE oi.order_id = s.order_id AND f.warehouse_id = s.warehouse_id) AS items,
                   ROW_NUMBER() OVER (PARTITION BY s.shipment_status
                                      ORDER BY s.estimated_delivery_date, s.shipment_id) AS urgency
              FROM shipments s
              JOIN warehouses w ON w.warehouse_id = s.warehouse_id
              JOIN orders o ON o.order_id = s.order_id
              JOIN locations l ON l.location_id = s.destination_location_id
             WHERE w.vendor_id = :v AND s.shipment_status IN ('CREATED', 'IN_TRANSIT')
            ) WHERE urgency <= 15
             ORDER BY CASE shipment_status WHEN 'CREATED' THEN 0 ELSE 1 END, urgency
            """,
            active, v=vendor_id,
        )
        counts = _query(
            """
            SELECT s.shipment_status AS status, COUNT(*) AS shipments
              FROM shipments s JOIN warehouses w ON w.warehouse_id = s.warehouse_id
             WHERE w.vendor_id = :v GROUP BY s.shipment_status
            """,
            active, v=vendor_id,
        )
        inventory = _query(
            """
            SELECT * FROM v_inventory_status WHERE vendor_id = :v
             ORDER BY CASE stock_status WHEN 'OUT_OF_STOCK' THEN 0 WHEN 'LOW' THEN 1 ELSE 2 END,
                      quantity, inventory_id
            """,
            active, v=vendor_id,
        )
        reorders = [r for r in admin.reorder_requests("OPEN", connection=active)
                    if r["warehouse_id"] in {i["warehouse_id"] for i in inventory}]
        return {
            "performance": performance[0],
            "shipment_counts": {row["status"]: row["shipments"] for row in counts},
            "dispatch_queue": queue,
            "inventory": inventory,
            "open_reorders": reorders,
        }
    finally:
        if owns:
            active.close()


def _owner_of(sql: str, key: int, what: str, connection) -> int:
    rows = _query(sql, connection, k=key)
    if not rows:
        raise AdminNotFoundError(f"{what} {key} does not exist.")
    return int(rows[0]["vendor_id"])


def update_shipment_status(vendor_id: int, shipment_id: int, status: str, *, connection=None) -> dict[str, Any]:
    owner = _owner_of(
        "SELECT w.vendor_id FROM shipments s JOIN warehouses w ON w.warehouse_id = s.warehouse_id "
        "WHERE s.shipment_id = :k", shipment_id, "Shipment", connection)
    if owner != vendor_id:
        raise PermissionDeniedError("This shipment leaves another vendor's warehouse.")
    return admin.update_shipment_status(shipment_id, status, connection=connection)


def restock(vendor_id: int, inventory_id: int, quantity: int, *, connection=None) -> dict[str, Any]:
    owner = _owner_of(
        "SELECT w.vendor_id FROM inventory i JOIN warehouses w ON w.warehouse_id = i.warehouse_id "
        "WHERE i.inventory_id = :k", inventory_id, "Inventory row", connection)
    if owner != vendor_id:
        raise PermissionDeniedError("This stock belongs to another vendor's warehouse.")
    return admin.restock(inventory_id, quantity, connection=connection)
