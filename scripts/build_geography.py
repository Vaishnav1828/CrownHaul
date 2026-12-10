"""Rebuild locations and delivery routes from real Indian city geography.

The first generated dataset placed every city on a straight diagonal line
(Chennai ended up in the Arabian Sea) with 5-57 km routes, so a delivery from
Chennai to Delhi took two hours.  This script replaces that with:

* real city-centre coordinates (approximate, to about 0.01 degrees);
* a road network: each location is joined to its 3 nearest neighbours
  (undirected), which keeps the graph connected and makes long journeys go
  through intermediate cities, as on highways;
* road distance = great-circle distance x 1.25 (roads are not straight;
  1.25 is a common detour factor for intercity road travel);
* travel time at 275 km per day, the middle of the 250-300 km an Indian
  truck covers in a day (KPMG, Jan 2026);
* shipping cost at Rs. 25 per km, within the Rs. 20-30/km quoted for small
  and medium trucks (TruckGuru 2026 rate guide).

These are documented modelling assumptions, not live routing or quotes.
Afterwards re-plan the orders on the new routes:

    python -m scripts.build_geography
    python -m scripts.repair_dataset
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

DATASET = Path(__file__).resolve().parent.parent / "dataset"

# location_id -> (latitude, longitude) of the city centre.
COORDINATES = {
    1: (13.0827, 80.2707),   # Chennai
    2: (12.9165, 79.1325),   # Vellore
    3: (12.9716, 77.5946),   # Bengaluru
    4: (17.3850, 78.4867),   # Hyderabad
    5: (19.0760, 72.8777),   # Mumbai
    6: (18.5204, 73.8567),   # Pune
    7: (28.6139, 77.2090),   # Delhi
    8: (22.5726, 88.3639),   # Kolkata
    9: (23.0225, 72.5714),   # Ahmedabad
    10: (11.0168, 76.9558),  # Coimbatore
    11: (9.9312, 76.2673),   # Kochi
    12: (26.9124, 75.7873),  # Jaipur
    13: (26.8467, 80.9462),  # Lucknow
    14: (22.7196, 75.8577),  # Indore
    15: (21.1458, 79.0882),  # Nagpur
    16: (12.2958, 76.6394),  # Mysuru
    17: (17.6868, 83.2185),  # Visakhapatnam
    18: (9.9252, 78.1198),   # Madurai
}
NEIGHBOURS = 3
ROAD_FACTOR = 1.25
KM_PER_DAY = 275
RUPEES_PER_KM = 25.0
EARTH_RADIUS_KM = 6371.0


def great_circle_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def road_network(coords: dict[int, tuple[float, float]], k: int = NEIGHBOURS) -> list[tuple[int, int, float]]:
    """Undirected k-nearest-neighbour edges as (a, b, road_km) with a < b."""

    edges: dict[tuple[int, int], float] = {}
    for a, point in coords.items():
        nearest = sorted((great_circle_km(point, coords[b]), b) for b in coords if b != a)[:k]
        for distance, b in nearest:
            edges[(min(a, b), max(a, b))] = round(distance * ROAD_FACTOR, 2)
    return [(a, b, km) for (a, b), km in sorted(edges.items())]


def is_connected(nodes: list[int], edges: list[tuple[int, int, float]]) -> bool:
    adjacent: dict[int, set[int]] = {n: set() for n in nodes}
    for a, b, _ in edges:
        adjacent[a].add(b)
        adjacent[b].add(a)
    seen, stack = {nodes[0]}, [nodes[0]]
    while stack:
        for nxt in adjacent[stack.pop()] - seen:
            seen.add(nxt)
            stack.append(nxt)
    return len(seen) == len(nodes)


def main() -> None:
    with open(DATASET / "locations.csv", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields, locations = list(reader.fieldnames or []), list(reader)
    ids = [int(row["location_id"]) for row in locations]
    if sorted(ids) != sorted(COORDINATES):
        raise SystemExit("locations.csv does not match the coordinate table in this script.")
    for row in locations:
        row["latitude"], row["longitude"] = (f"{v:.4f}" for v in COORDINATES[int(row["location_id"])])
    with open(DATASET / "locations.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(locations)

    edges = road_network(COORDINATES)
    if not is_connected(ids, edges):
        raise SystemExit("The road network is not connected; increase NEIGHBOURS.")
    with open(DATASET / "delivery_routes.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["route_id", "source_location_id", "destination_location_id",
                         "distance_km", "travel_time_min", "shipping_cost"])
        for route_id, (a, b, km) in enumerate(edges, start=1):
            minutes = max(1, round(km / KM_PER_DAY * 24 * 60))
            writer.writerow([route_id, a, b, f"{km:.2f}", minutes, f"{km * RUPEES_PER_KM:.2f}"])
    print(f"locations: {len(locations)} with real coordinates; routes: {len(edges)} "
          f"(each city joined to its {NEIGHBOURS} nearest), connected.")


if __name__ == "__main__":
    main()
