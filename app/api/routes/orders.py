"""Order transaction and order-detail endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.schemas import (
    MultiItemOrderRequest, MultiItemOrderResponse, OrderDetailsResponse, OrderPlacementResponse,
    OrderRequest, PlacedLineResponse, PlacedShipmentResponse, ShipmentResponse,
)
from app.api.security import require
from app.auth import CurrentUser
from app.multi_orders import place_multi_item_order
from app.orders import get_order_details, place_order


router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("", response_model=OrderPlacementResponse, status_code=status.HTTP_201_CREATED)
def create_order(request: OrderRequest, user: CurrentUser = Depends(require("CUSTOMER"))) -> OrderPlacementResponse:
    """Place an order for the logged-in customer."""
    result = place_order(
        user_id=user.user_id, product_id=request.product_id, quantity=request.quantity,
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


@router.post("/multi-item", response_model=MultiItemOrderResponse, status_code=status.HTTP_201_CREATED)
def create_multi_item_order(request: MultiItemOrderRequest,
                            user: CurrentUser = Depends(require("CUSTOMER"))) -> MultiItemOrderResponse:
    """Optimize the logged-in customer's cart and commit it as one order in one transaction."""

    result = place_multi_item_order(
        user.user_id,
        [item.model_dump() for item in request.items],
        request.customer_location_id,
        request.payment_method.value,
    )
    if not result.is_successful:
        raise HTTPException(status_code=409, detail=result.message)
    return MultiItemOrderResponse(
        status=result.status, message=result.message, order_id=result.order_id,
        lines=[PlacedLineResponse(**line.__dict__) for line in result.lines],
        shipments=[PlacedShipmentResponse(**shipment.__dict__) for shipment in result.shipments],
        product_amount=result.product_amount, shipping_cost=result.shipping_cost,
        total_amount=result.total_amount,
    )


@router.get("/{order_id}", response_model=OrderDetailsResponse)
def order_details(order_id: int, user: CurrentUser = Depends(require("CUSTOMER", "ADMIN"))) -> OrderDetailsResponse:
    """A customer sees only their own orders; an admin sees any order."""
    owner = user.user_id if user.role == "CUSTOMER" else None
    return OrderDetailsResponse(**get_order_details(order_id, owner))
