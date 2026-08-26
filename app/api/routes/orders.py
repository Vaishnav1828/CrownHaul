"""Order transaction and order-detail endpoints."""

from fastapi import APIRouter, HTTPException, Query, status

from app.api.schemas import OrderDetailsResponse, OrderPlacementResponse, OrderRequest, ShipmentResponse
from app.orders import get_order_details, place_order


router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("", response_model=OrderPlacementResponse, status_code=status.HTTP_201_CREATED)
def create_order(request: OrderRequest) -> OrderPlacementResponse:
    result = place_order(
        user_id=request.user_id, product_id=request.product_id, quantity=request.quantity,
        customer_location_id=request.customer_location_id, payment_method=request.payment_method.value,
        selected_vendor_id=request.selected_vendor_id,
        selected_warehouse_id=request.selected_warehouse_id,
    )
    if not result.is_successful:
        raise HTTPException(status_code=409, detail=result.message)
    shipment = None if result.shipment is None else ShipmentResponse(**result.shipment.__dict__)
    return OrderPlacementResponse(
        status=result.status, message=result.message, order_id=result.order_id,
        product_name=result.product_name, quantity=result.quantity, vendor_name=result.vendor_name,
        warehouse_name=result.warehouse_name, product_amount=result.product_amount,
        shipping_cost=result.shipping_cost, total_amount=result.total_amount, shipment=shipment,
    )


@router.get("/{order_id}", response_model=OrderDetailsResponse)
def order_details(order_id: int, user_id: int = Query(gt=0)) -> OrderDetailsResponse:
    return OrderDetailsResponse(**get_order_details(order_id, user_id))
