"""FastAPI dependencies: who is calling, and may they do this?"""

from __future__ import annotations

from typing import Callable

from fastapi import Depends, Header

from app.auth import AuthenticationError, CurrentUser, read_token, require_role


def current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    """The user named by an ``Authorization: Bearer <token>`` header."""

    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthenticationError("Please log in to continue.")
    return read_token(authorization.split(" ", 1)[1].strip())


def require(*roles: str) -> Callable[[CurrentUser], CurrentUser]:
    """Dependency factory: the caller must be logged in with one of ``roles``."""

    def dependency(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        return require_role(user, *roles)

    return dependency
