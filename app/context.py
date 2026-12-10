"""Read-only user-context and delivery-location queries for the prototype UI."""

from __future__ import annotations

from dataclasses import dataclass

import oracledb

from .db import get_connection


class UserContextNotFoundError(ValueError):
    """Raised when the prototype user context names no existing user."""


class UserContextInvalidError(ValueError):
    """Raised when an existing user cannot act as a customer context."""


@dataclass(frozen=True)
class CustomerContext:
    user_id: int
    name: str
    role: str


@dataclass(frozen=True)
class DeliveryLocation:
    location_id: int
    location_name: str
    city: str
    location_type: str
    latitude: float | None = None
    longitude: float | None = None


def get_customer_context(
    user_id: int, *, connection: oracledb.Connection | None = None
) -> CustomerContext:
    """Validate and return a customer-only UI context without exposing credentials."""

    if user_id <= 0:
        raise UserContextNotFoundError("User ID must be greater than zero.")
    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        with active_connection.cursor() as cursor:
            cursor.execute(
                "SELECT user_id, name, role FROM users WHERE user_id = :user_id",
                user_id=user_id,
            )
            row = cursor.fetchone()
        if row is None:
            raise UserContextNotFoundError(f"User ID {user_id} does not exist.")
        if row[2] != "CUSTOMER":
            raise UserContextInvalidError(f"User ID {user_id} is not a customer account.")
        return CustomerContext(int(row[0]), str(row[1]), str(row[2]))
    finally:
        if owns_connection:
            active_connection.close()


def list_route_edges(*, connection: oracledb.Connection | None = None) -> list[dict[str, object]]:
    """Every delivery route, for drawing the network map."""

    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        with active_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT route_id, source_location_id, destination_location_id,
                       distance_km, travel_time_min, shipping_cost
                FROM delivery_routes ORDER BY route_id
                """
            )
            return [
                {"route_id": int(r[0]), "source_location_id": int(r[1]), "destination_location_id": int(r[2]),
                 "distance_km": float(r[3]), "travel_time_min": int(r[4]), "shipping_cost": float(r[5])}
                for r in cursor
            ]
    finally:
        if owns_connection:
            active_connection.close()


def list_delivery_locations(
    *, connection: oracledb.Connection | None = None
) -> tuple[DeliveryLocation, ...]:
    """Return existing Oracle locations for the delivery-location selector."""

    owns_connection = connection is None
    active_connection = connection or get_connection()
    try:
        with active_connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT location_id, location_name, city, location_type, latitude, longitude
                FROM locations
                ORDER BY city, location_name, location_id
                """
            )
            return tuple(
                DeliveryLocation(int(row[0]), str(row[1]), str(row[2]), str(row[3]),
                                 None if row[4] is None else float(row[4]),
                                 None if row[5] is None else float(row[5]))
                for row in cursor
            )
    finally:
        if owns_connection:
            active_connection.close()
