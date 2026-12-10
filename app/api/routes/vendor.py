"""Vendor endpoints: scoped to the logged-in vendor's own warehouses."""

from typing import Any

from fastapi import APIRouter, Depends, Path

from app import vendor
from app.api.routes.admin import RestockRequest, ShipmentStatusRequest
from app.api.security import require
from app.auth import CurrentUser


router = APIRouter(prefix="/api/vendor", tags=["vendor"])
vendor_only = require("VENDOR")


@router.get("/dashboard")
def dashboard(user: CurrentUser = Depends(vendor_only)) -> dict[str, Any]:
    """Sales, dispatch queue, stock and open reorders for the vendor's warehouses."""
    return vendor.dashboard(user.vendor_id)


@router.post("/shipments/{shipment_id}/status")
def shipment_status(request: ShipmentStatusRequest, shipment_id: int = Path(gt=0),
                    user: CurrentUser = Depends(vendor_only)) -> dict[str, Any]:
    return vendor.update_shipment_status(user.vendor_id, shipment_id, request.status)


@router.post("/inventory/{inventory_id}/restock")
def restock(request: RestockRequest, inventory_id: int = Path(gt=0),
            user: CurrentUser = Depends(vendor_only)) -> dict[str, Any]:
    return vendor.restock(user.vendor_id, inventory_id, request.quantity)
