"""Operations and reporting endpoints backed by Oracle views and PL/SQL."""

from typing import Any

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field

from app import admin
from app.api.security import require


router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require("ADMIN"))])


class RestockRequest(BaseModel):
    quantity: int = Field(gt=0, le=100_000)


class ShipmentStatusRequest(BaseModel):
    status: str = Field(pattern="^(IN_TRANSIT|DELIVERED|CANCELLED)$")


@router.get("/inventory-status")
def inventory_status(status: str | None = Query(default=None, pattern="^(OK|LOW|OUT_OF_STOCK)$")) -> list[dict[str, Any]]:
    """Stock per warehouse and product from the v_inventory_status view."""
    return admin.inventory_status(status)


@router.get("/reorder-requests")
def reorder_requests(status: str | None = Query(default="OPEN", pattern="^(OPEN|FULFILLED|CANCELLED)$")) -> list[dict[str, Any]]:
    """Reorder requests opened automatically by the trg_inventory_reorder trigger."""
    return admin.reorder_requests(status)


@router.post("/inventory/{inventory_id}/restock")
def restock(request: RestockRequest, inventory_id: int = Path(gt=0)) -> dict[str, Any]:
    """Add stock through crownhaul_ops.restock (audited; closes open reorders)."""
    return admin.restock(inventory_id, request.quantity)


@router.post("/shipments/{shipment_id}/status")
def shipment_status(request: ShipmentStatusRequest, shipment_id: int = Path(gt=0)) -> dict[str, Any]:
    """Advance a shipment via crownhaul_ops.update_shipment_status."""
    return admin.update_shipment_status(shipment_id, request.status)


@router.get("/orders/{order_id}/status-history")
def status_history(order_id: int = Path(gt=0)) -> list[dict[str, Any]]:
    """Order status changes recorded by the trg_order_status_history trigger."""
    return admin.order_status_history(order_id)


@router.get("/vendor-performance")
def vendor_performance() -> list[dict[str, Any]]:
    """Vendor leaderboard from v_vendor_performance (RANK, RATIO_TO_REPORT)."""
    return admin.vendor_performance()


@router.get("/monthly-revenue")
def monthly_revenue() -> list[dict[str, Any]]:
    """Monthly revenue from the mv_monthly_revenue materialized view."""
    return admin.monthly_revenue()


@router.post("/reports/refresh", status_code=204)
def refresh_reports() -> None:
    """Refresh mv_monthly_revenue (complete refresh)."""
    admin.refresh_reports()
