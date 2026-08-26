"""Delivery-route graph loading and shortest-shipping-cost routing."""

from __future__ import annotations

from dataclasses import dataclass
import heapq
from typing import Iterable

import oracledb


@dataclass(frozen=True)
class RouteLeg:
    route_id: int
    source_location_id: int
    destination_location_id: int
    distance_km: float
    travel_time_min: int
    shipping_cost: float


@dataclass(frozen=True)
class RouteResult:
    location_ids: tuple[int, ...]
    location_names: tuple[str, ...]
    legs: tuple[RouteLeg, ...]
    total_shipping_cost: float
    total_distance_km: float
    total_travel_time_min: int


class RouteGraph:
    """An in-memory route graph loaded from the delivery_routes table."""

    def __init__(
        self,
        adjacency: dict[int, list[RouteLeg]],
        location_names: dict[int, str],
        *,
        bidirectional: bool,
    ) -> None:
        self._adjacency = adjacency
        self._location_names = location_names
        self.bidirectional = bidirectional

    def shortest_shipping_route(
        self, start_location_id: int, target_location_id: int
    ) -> RouteResult | None:
        """Return the cheapest route, or None if the destination is unreachable."""

        if (
            start_location_id not in self._adjacency
            or target_location_id not in self._adjacency
        ):
            return None

        if start_location_id == target_location_id:
            name = self._location_names.get(start_location_id, str(start_location_id))
            return RouteResult(
                location_ids=(start_location_id,),
                location_names=(name,),
                legs=(),
                total_shipping_cost=0.0,
                total_distance_km=0.0,
                total_travel_time_min=0,
            )

        distances = {location_id: float("inf") for location_id in self._adjacency}
        previous: dict[int, tuple[int, RouteLeg] | None] = {
            location_id: None for location_id in self._adjacency
        }
        distances[start_location_id] = 0.0
        queue: list[tuple[float, int]] = [(0.0, start_location_id)]

        while queue:
            current_cost, current_location = heapq.heappop(queue)
            if current_cost != distances[current_location]:
                continue
            if current_location == target_location_id:
                break

            for leg in self._adjacency[current_location]:
                next_cost = current_cost + leg.shipping_cost
                if next_cost < distances[leg.destination_location_id]:
                    distances[leg.destination_location_id] = next_cost
                    previous[leg.destination_location_id] = (current_location, leg)
                    heapq.heappush(
                        queue, (next_cost, leg.destination_location_id))

        if distances[target_location_id] == float("inf"):
            return None

        location_ids = [target_location_id]
        legs: list[RouteLeg] = []
        current_location = target_location_id
        while current_location != start_location_id:
            previous_step = previous[current_location]
            if previous_step is None:  # Defensive guard for an invalid graph.
                return None
            current_location, leg = previous_step
            location_ids.append(current_location)
            legs.append(leg)

        location_ids.reverse()
        legs.reverse()
        return RouteResult(
            location_ids=tuple(location_ids),
            location_names=tuple(
                self._location_names.get(location_id, f"Location {location_id}")
                for location_id in location_ids
            ),
            legs=tuple(legs),
            total_shipping_cost=distances[target_location_id],
            total_distance_km=sum(leg.distance_km for leg in legs),
            total_travel_time_min=sum(leg.travel_time_min for leg in legs),
        )


def _route_leg(row: Iterable[object]) -> RouteLeg:
    route_id, source, destination, distance, travel_time, cost = row
    return RouteLeg(
        route_id=int(route_id),
        source_location_id=int(source),
        destination_location_id=int(destination),
        distance_km=float(distance),
        travel_time_min=int(travel_time),
        shipping_cost=float(cost),
    )


def load_route_graph(
    connection: oracledb.Connection, *, bidirectional: bool = True
) -> RouteGraph:
    """Load delivery routes.

    ``bidirectional=True`` preserves the original prototype behaviour, which
    considered each stored edge usable in both directions.  Set it to False
    when the database rows represent directed routes.
    """

    with connection.cursor() as cursor:
        cursor.execute("SELECT location_id, location_name FROM locations")
        location_names = {int(location_id): location_name for location_id, location_name in cursor}

        adjacency: dict[int, list[RouteLeg]] = {
            location_id: [] for location_id in location_names
        }
        cursor.execute(
            """
            SELECT route_id, source_location_id, destination_location_id,
                   distance_km, travel_time_min, shipping_cost
            FROM delivery_routes
            """
        )
        for row in cursor:
            leg = _route_leg(row)
            adjacency.setdefault(leg.source_location_id, []).append(leg)
            adjacency.setdefault(leg.destination_location_id, [])
            if bidirectional:
                reverse_leg = RouteLeg(
                    route_id=leg.route_id,
                    source_location_id=leg.destination_location_id,
                    destination_location_id=leg.source_location_id,
                    distance_km=leg.distance_km,
                    travel_time_min=leg.travel_time_min,
                    shipping_cost=leg.shipping_cost,
                )
                adjacency[reverse_leg.source_location_id].append(reverse_leg)

    return RouteGraph(adjacency, location_names, bidirectional=bidirectional)
