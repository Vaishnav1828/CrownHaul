"""Login headers for API tests."""

from __future__ import annotations

from app.auth import CurrentUser, issue_token


def bearer(role: str, user_id: int = 1, vendor_id: int | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(CurrentUser(user_id, role, vendor_id))}"}


CUSTOMER = bearer("CUSTOMER", 7)
ADMIN = bearer("ADMIN", 501)
VENDOR = bearer("VENDOR", 506, vendor_id=5)
