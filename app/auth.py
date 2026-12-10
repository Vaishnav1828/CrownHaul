"""Passwords, login tokens and the logged-in user.

* Passwords are hashed with PBKDF2-HMAC-SHA256 (Python standard library),
  stored as ``pbkdf2_sha256$<iterations>$<salt>$<hash>``.
* A login returns a signed token: ``<payload>.<signature>``, where the
  payload is base64url JSON {sub, role, vendor_id, exp} and the signature is
  HMAC-SHA256 with CROWNHAUL_AUTH_SECRET.  Tokens expire after 8 hours.
  Tampering with the payload breaks the signature.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import warnings
from dataclasses import dataclass

import oracledb

from .db import get_connection

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 200_000
TOKEN_LIFETIME_SECONDS = 8 * 60 * 60
ROLES = frozenset({"CUSTOMER", "VENDOR", "ADMIN"})


class AuthenticationError(Exception):
    """Missing, invalid or expired credentials (HTTP 401)."""


class PermissionDeniedError(Exception):
    """Authenticated, but not allowed to do this (HTTP 403)."""


@dataclass(frozen=True)
class CurrentUser:
    user_id: int
    role: str
    vendor_id: int | None = None
    name: str | None = None


# --- passwords -----------------------------------------------------------------------------------
def hash_password(password: str, *, iterations: int = ITERATIONS, salt: str | None = None) -> str:
    if not password:
        raise ValueError("Password cannot be empty.")
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations).hex()
    return f"{ALGORITHM}${iterations}${salt}${digest}"


def verify_password(password: str, stored: str | None) -> bool:
    try:
        algorithm, iterations, salt, digest = (stored or "").split("$")
    except ValueError:
        return False
    if algorithm != ALGORITHM:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
    return hmac.compare_digest(candidate, digest)


# --- tokens -----------------------------------------------------------------------------------------
_fallback_secret: str | None = None


def _secret() -> bytes:
    global _fallback_secret
    configured = os.getenv("CROWNHAUL_AUTH_SECRET")
    if configured:
        return configured.encode()
    if _fallback_secret is None:
        warnings.warn("CROWNHAUL_AUTH_SECRET is not set; using a random secret, so logins end when the API restarts.")
        _fallback_secret = secrets.token_hex(32)
    return _fallback_secret.encode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue_token(user: CurrentUser, *, now: float | None = None, lifetime: int = TOKEN_LIFETIME_SECONDS) -> str:
    payload = {"sub": user.user_id, "role": user.role, "vendor_id": user.vendor_id,
               "exp": int((now or time.time()) + lifetime)}
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signature = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{signature}"


def read_token(token: str, *, now: float | None = None) -> CurrentUser:
    try:
        body, signature = token.split(".")
    except (AttributeError, ValueError):
        raise AuthenticationError("Malformed login token.") from None
    expected = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        raise AuthenticationError("Invalid login token.")
    try:
        payload = json.loads(_unb64(body))
    except ValueError:
        raise AuthenticationError("Malformed login token.") from None
    if payload.get("exp", 0) < (now or time.time()):
        raise AuthenticationError("Your session has expired; please log in again.")
    if payload.get("role") not in ROLES:
        raise AuthenticationError("Invalid login token.")
    return CurrentUser(int(payload["sub"]), payload["role"], payload.get("vendor_id"))


# --- login -------------------------------------------------------------------------------------------
def login(email: str, password: str, *, connection: oracledb.Connection | None = None) -> tuple[str, CurrentUser]:
    """Check credentials and return (token, user).  Same error for every failure."""

    owns = connection is None
    active = connection or get_connection()
    try:
        with active.cursor() as cursor:
            cursor.execute(
                "SELECT user_id, name, role, vendor_id, password_hash FROM users WHERE LOWER(email) = LOWER(:email)",
                email=email.strip(),
            )
            row = cursor.fetchone()
            if row is None or not verify_password(password, row[4]):
                raise AuthenticationError("Incorrect email or password.")
            cursor.execute("UPDATE users SET last_login_at = SYSTIMESTAMP WHERE user_id = :u", u=row[0])
        active.commit()
        user = CurrentUser(int(row[0]), str(row[2]), None if row[3] is None else int(row[3]), str(row[1]))
        return issue_token(user), user
    finally:
        if owns:
            active.close()


def require_role(user: CurrentUser, *roles: str) -> CurrentUser:
    if user.role not in roles:
        raise PermissionDeniedError(f"This action needs the {' or '.join(roles).lower()} role.")
    return user
