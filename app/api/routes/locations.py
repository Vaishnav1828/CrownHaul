"""Read-only delivery-location endpoint."""

from fastapi import APIRouter

from app.api.schemas import DeliveryLocationResponse
from app.context import list_delivery_locations


router = APIRouter(prefix="/api/locations", tags=["locations"])


@router.get("", response_model=list[DeliveryLocationResponse])
def locations() -> list[DeliveryLocationResponse]:
    return [DeliveryLocationResponse(**item.__dict__) for item in list_delivery_locations()]
