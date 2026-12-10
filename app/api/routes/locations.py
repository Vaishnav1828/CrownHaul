"""Read-only delivery-location endpoint."""

from fastapi import APIRouter

from app.api.schemas import DeliveryLocationResponse, NetworkResponse, RouteEdgeResponse
from app.context import list_delivery_locations, list_route_edges


router = APIRouter(prefix="/api/locations", tags=["locations"])


@router.get("", response_model=list[DeliveryLocationResponse])
def locations() -> list[DeliveryLocationResponse]:
    return [DeliveryLocationResponse(**item.__dict__) for item in list_delivery_locations()]


network_router = APIRouter(prefix="/api/network", tags=["locations"])


@network_router.get("", response_model=NetworkResponse)
def network() -> NetworkResponse:
    """Locations with coordinates plus every delivery route, for the map."""
    return NetworkResponse(
        locations=[DeliveryLocationResponse(**item.__dict__) for item in list_delivery_locations()],
        routes=[RouteEdgeResponse(**edge) for edge in list_route_edges()],
    )
