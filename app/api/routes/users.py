"""Read-only customer endpoints."""

from fastapi import APIRouter, Depends, Path

from app.api.schemas import CustomerContextResponse, OrderHistoryEntryResponse, OrderHistoryResponse
from app.api.security import require
from app.context import get_customer_context
from app.orders import get_user_order_history


router = APIRouter(prefix="/api/users", tags=["users"], dependencies=[Depends(require("ADMIN"))])


@router.get("/{user_id}/orders", response_model=OrderHistoryResponse)
def user_orders(user_id: int = Path(gt=0)) -> OrderHistoryResponse:
    """Return summary rows only; order details remain at GET /api/orders/{id}."""

    orders = get_user_order_history(user_id)
    return OrderHistoryResponse(
        user_id=user_id,
        orders=[OrderHistoryEntryResponse(**item.__dict__) for item in orders],
    )


@router.get("/{user_id}", response_model=CustomerContextResponse)
def user_context(user_id: int = Path(gt=0)) -> CustomerContextResponse:
    """Validate the selected prototype customer without returning sensitive fields."""

    return CustomerContextResponse(**get_customer_context(user_id).__dict__)
