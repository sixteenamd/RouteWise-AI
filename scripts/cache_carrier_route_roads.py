"""Save a few public demonstration geometries, without routing any user shipments."""

import argparse
from datetime import datetime, timezone
import json
from math import hypot, isfinite
from pathlib import Path
from time import sleep
from urllib.error import URLError
from urllib.request import Request, urlopen

from src.education.carrier_routes import estimate_route, facility_catalog, mainland, miles_between, route_key
from src.education.public_data import REFERENCES, census_points

ENDPOINT = "https://routing.openstreetmap.de/routed-car/route/v1/driving"
DEMO_SHIPMENTS = (
    ("90210", "80202", ("USPS", "GROUND_ADVANTAGE")),
    ("90210", "80202", ("UPS", "GROUND")),
    ("90210", "80202", ("FEDEX", "GROUND")),
    ("90210", "80202", ("UPS", "2ND_DAY_AIR")),
    ("90210", "80202", ("FEDEX", "2DAY")),
)
MAX_BYTES = 512_000


def thin_geometry(geometry, tolerance=.0007):
    """Keep endpoints and visible bends while bounding WebGL transfer size."""
    keep = {0, len(geometry) - 1}
    pending = [(0, len(geometry) - 1)]
    while pending:
        first, last = pending.pop()
        x, y = geometry[first]
        dx, dy = geometry[last][0] - x, geometry[last][1] - y
        square = dx**2 + dy**2
        farthest, offset = None, tolerance
        for index in range(first + 1, last):
            px, py = geometry[index][0] - x, geometry[index][1] - y
            along = max(0., min(1., (px * dx + py * dy) / square)) if square else 0.
            distance = hypot(px - along * dx, py - along * dy)
            if distance > offset:
                farthest, offset = index, distance
        if farthest is not None:
            keep.add(farthest)
            pending.extend(((first, farthest), (farthest, last)))
    return [geometry[index] for index in sorted(keep)]


def read_route(points, opener=urlopen):
    normalized = tuple(tuple(map(float, point.split(","))) for point in route_key(points).split(";"))
    url = f"{ENDPOINT}/{route_key(normalized)}?overview=full&steps=false&geometries=geojson"
    request = Request(url, headers={
        "User-Agent": "RouteWise AI academic map demo (+https://github.com/sixteenamd/RouteWise-AI)",
        "Referer": "https://routewise-ai.streamlit.app/",
    })
    try:
        with opener(request, timeout=8) as response:
            if response.geturl() != url:
                return None
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return None
        payload = json.loads(raw)
        if payload.get("code") != "Ok":
            return None
        route = payload["routes"][0]
        distance = route["distance"]
        geometry = route["geometry"]["coordinates"]
        if route["geometry"]["type"] != "LineString" or not 2 <= len(geometry) <= 30_000:
            return None
        if not all(mainland(point) for point in geometry):
            return None
        if (miles_between(normalized[0], geometry[0]) > .5
                or miles_between(normalized[-1], geometry[-1]) > .5):
            return None
        if any(min(miles_between(point, vertex) for vertex in geometry) > .5 for point in normalized[1:-1]):
            return None
        if type(distance) not in (int, float) or not isfinite(distance):
            return None
        measured = sum(miles_between(a, b) for a, b in zip(geometry, geometry[1:])) * 1609.344
        if measured <= 0 or not measured * .95 <= distance <= measured * 1.05:
            return None
        return {"meters": distance, "geometry": thin_geometry(geometry)}
    except (OSError, URLError, ValueError, AttributeError, KeyError, IndexError, TypeError):
        return None


def refresh(path):
    if path.exists():
        catalog = json.loads(path.read_text(encoding="utf-8"))
    else:
        catalog = {"schema_version": 1, "source_url": "https://routing.openstreetmap.de/about.html",
                   "profile": "OSRM car", "license": "ODbL-1.0", "routes": {}}
    routes = catalog["routes"]
    _, facilities = facility_catalog()
    postals = census_points()
    for origin, destination, service in DEMO_SHIPMENTS:
        start, end = (tuple(reversed(postals[postal])) for postal in (origin, destination))
        route = estimate_route(start, end, service, facilities, {})
        for leg in route.legs:
            if leg.kind != "schematic":
                continue
            key = route_key(leg.points)
            if key in routes:
                continue
            result = read_route(leg.points)
            if result is None:
                print(f"{origin} → {destination} {service[0]}: no usable road geometry")
            else:
                result["retrieved_date"] = datetime.now(timezone.utc).date().isoformat()
                routes[key] = result
                print(f"{origin} → {destination} {service[0]}: cached {len(result['geometry'])} points")
            sleep(1.1)
    path.write_text(json.dumps(catalog, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", required=True, help="Explicitly request public demo routes")
    parser.add_argument("--output", type=Path, default=REFERENCES / "carrier_route_roads_v1.json")
    args = parser.parse_args()
    refresh(args.output)


if __name__ == "__main__":
    main()
