"""Run the reusable Dijkstra route service."""

from __future__ import annotations

import argparse

from app.db import oracle_connection
from app.routing import load_route_graph


def main() -> None:
    parser = argparse.ArgumentParser(description="CrownHaul Dijkstra route demo")
    parser.add_argument("--start-location-id", type=int, default=4)
    parser.add_argument("--target-location-id", type=int, default=1)
    parser.add_argument("--directed-routes", action="store_true")
    args = parser.parse_args()

    with oracle_connection() as connection:
        graph = load_route_graph(
            connection, bidirectional=not args.directed_routes
        )
        result = graph.shortest_shipping_route(
            args.start_location_id, args.target_location_id
        )

    print("\n======================================")
    print("CROWNHAUL DIJKSTRA ROUTE OPTIMIZER")
    print("======================================")
    if result is None:
        print("No route found.")
        return

    print("\nShortest-cost route:")
    for location_name in result.location_names:
        print("->", location_name)
    print(f"\nTotal shipping cost: Rs.{result.total_shipping_cost:,.2f}")
    print(f"Total distance: {result.total_distance_km:,.2f} km")
    print(f"Total travel time: {result.total_travel_time_min} min")


if __name__ == "__main__":
    main()
