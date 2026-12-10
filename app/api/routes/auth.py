"""Login and the logged-in user's own data."""

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app import auth
from app.admin import _query
from app.api.schemas import OrderHistoryEntryResponse, OrderHistoryResponse
from app.api.security import current_user, require
from app.orders import get_user_order_history


router = APIRouter(tags=["auth"])


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=150)
    password: str = Field(min_length=1, max_length=200)


class UserResponse(BaseModel):
    user_id: int
    name: str
    email: str
    role: str
    vendor_id: int | None = None
    vendor_name: str | None = None


class LoginResponse(BaseModel):
    token: str
    user: UserResponse


def _profile(user_id: int) -> dict[str, Any]:
    rows = _query(
        """SELECT u.user_id, u.name, u.email, u.role, u.vendor_id, v.vendor_name
             FROM users u LEFT JOIN vendors v ON v.vendor_id = u.vendor_id
            WHERE u.user_id = :u""",
        u=user_id,
    )
    if not rows:
        raise auth.AuthenticationError("This account no longer exists.")
    return rows[0]


@router.post("/api/auth/login", response_model=LoginResponse)
def login(request: LoginRequest) -> LoginResponse:
    token, user = auth.login(request.email, request.password)
    return LoginResponse(token=token, user=UserResponse(**_profile(user.user_id)))


@router.get("/api/me", response_model=UserResponse)
def me(user: auth.CurrentUser = Depends(current_user)) -> UserResponse:
    return UserResponse(**_profile(user.user_id))


@router.get("/api/me/orders", response_model=OrderHistoryResponse)
def my_orders(user: auth.CurrentUser = Depends(require("CUSTOMER"))) -> OrderHistoryResponse:
    orders = get_user_order_history(user.user_id)
    return OrderHistoryResponse(
        user_id=user.user_id, orders=[OrderHistoryEntryResponse(**item.__dict__) for item in orders])
