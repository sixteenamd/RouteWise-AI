"""Illustrative ZIP-to-ZIP routing. No prediction code or network I/O."""

from dataclasses import dataclass
from functools import lru_cache
from itertools import product
import json
from math import asin, cos, isfinite, radians, sin, sqrt

from src.education.public_data import REFERENCES

Point = tuple[float, float]
SERVICES = {
    ("USPS", "GROUND_ADVANTAGE"): False,
    ("USPS", "PRIORITY_MAIL"): True,
    ("UPS", "GROUND"): False,
    ("UPS", "2ND_DAY_AIR"): True,
    ("FEDEX", "GROUND"): False,
    ("FEDEX", "2DAY"): True,
}
ROLES = {
    "local processing facility", "package center", "regional sorting hub",
    "national distribution hub", "ground distribution center", "air gateway",
    "destination delivery facility",
}
HUB_ROLES = {"regional sorting hub", "national distribution hub", "ground distribution center"}
DISCLOSURE = (
    "This route is a geographic estimate based on publicly documented carrier facilities and available "
    "transportation-network data. It is not a carrier-confirmed itinerary or live shipment tracking "
    "information. Route visualization does not affect RouteWise predictions or recommendations."
)


@dataclass(frozen=True)
class Facility:
    id: str
    carrier: str
    name: str
    role: str
    position: Point
    ground: bool
    air: bool
    city: str
    state: str
    source: str
    address: str = ""


@dataclass(frozen=True)
class Leg:
    points: tuple[Point, ...]
    kind: str
    miles: float | None = None


@dataclass(frozen=True)
class Route:
    facilities: tuple[Facility, ...]
    legs: tuple[Leg, ...]
    note: str


def valid_point(point):
    if not isinstance(point, (list, tuple)) or len(point) != 2:
        return False
    return (all(type(value) in (float, int) and isfinite(value) for value in point)
            and -180 <= point[0] <= 180 and -90 <= point[1] <= 90)


def mainland(point):
    return valid_point(point) and -125 <= point[0] <= -66 and 24 <= point[1] <= 50


def miles_between(first, last):
    lon1, lat1, lon2, lat2 = map(radians, (*first, *last))
    value = sin((lat2 - lat1) / 2)**2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2)**2
    return 3958.76 * 2 * asin(sqrt(min(value, 1)))


@lru_cache
def facility_catalog():
    with (REFERENCES / "carrier_route_facilities_v1.json").open(encoding="utf-8") as source:
        catalog = json.load(source)
    facilities = tuple(Facility(
        row["id"], row["carrier"], row["name"], row["role"], tuple(row["coordinates"]),
        row["ground"], row["air"], row["city"], row["state"], row["source_url"],
        row.get("street_address") or "",
    ) for row in catalog["facilities"])
    return catalog["coverage"], facilities


def route_key(points):
    # Coordinates are stored at the same precision used for the routing request.
    return ";".join(f"{lon:.5f},{lat:.5f}" for lon, lat in points)


@lru_cache
def road_catalog():
    with (REFERENCES / "carrier_route_roads_v1.json").open(encoding="utf-8") as source:
        return json.load(source)["routes"]


def surface_leg(points, roads):
    entry = roads.get(route_key(points))
    if entry:
        return Leg(tuple(map(tuple, entry["geometry"])), "road", entry["meters"] / 1609.344)
    return Leg(points, "schematic")


def nearby(facilities, point, limit):
    distances = [(miles_between(point, facility.position), facility) for facility in facilities]
    return [facility for distance, facility in sorted(distances, key=lambda row: (row[0], row[1].id))
            if distance <= limit][:6]


def endpoint_pair(start, end, facilities, direct, limit, detour):
    candidates = []
    for first, last in product(nearby(facilities, start, limit), nearby(facilities, end, limit)):
        if first.id == last.id:
            continue
        first_miles, last_miles = miles_between(start, first.position), miles_between(last.position, end)
        path_length = first_miles + miles_between(first.position, last.position) + last_miles
        if path_length <= direct * detour and first_miles + last_miles <= direct * .45:
            # Penalize distant endpoint facilities even where they're exactly on the corridor.
            candidates.append((path_length + first_miles + last_miles, first.id, last.id, first, last))
    return min(candidates)[-2:] if candidates else ()


def compatible_hub(start, end, first, last, facilities, direct):
    baseline = miles_between(first.position, last.position)
    if direct < 800 or baseline < 400:
        return ()
    outer = miles_between(start, first.position) + miles_between(last.position, end)
    candidates = []
    for hub in facilities:
        if hub.role not in HUB_ROLES or hub in (first, last):
            continue
        early, late = miles_between(first.position, hub.position), miles_between(hub.position, last.position)
        if min(early, late) >= baseline * .2 and max(early, late) <= baseline * .8:
            if early + late <= baseline * 1.08 and outer + early + late <= direct * 1.16:
                candidates.append((early + late, hub.id, hub))
    return (min(candidates)[2],) if candidates else ()


def estimate_route(start, end, service, facilities, roads, *, same_zip=False, surface_only=False):
    """Infer up to three intermediate facilities from documented locations."""
    if not valid_point(start) or not valid_point(end):
        return Route((), (), "A ZIP-area center is unavailable.")
    if same_zip or tuple(start) == tuple(end):
        return Route((), (), "Same ZIP-area center. No intermediate route is inferred.")
    start, end = tuple(start), tuple(end)
    if not mainland(start) or not mainland(end):
        return Route((), (), "Carrier route mapping covers the contiguous U.S. only.")
    if service not in SERVICES:
        return Route((), (surface_leg((start, end), roads),), "No supported map service is selected.")

    direct = miles_between(start, end)
    carrier_facilities = tuple(facility for facility in facilities if facility.carrier == service[0])
    if SERVICES[service] and direct >= 700 and not surface_only:
        gateways = tuple(facility for facility in carrier_facilities if facility.air and facility.ground)
        pair = endpoint_pair(start, end, gateways, direct, 85, 1.22)
        if pair:
            first, last = (facility.position for facility in pair)
            legs = (surface_leg((start, first), roads), Leg((first, last), "air"),
                    surface_leg((last, end), roads))
            return Route(pair, legs, "Illustrative surface and hypothetical air")

    ground = tuple(facility for facility in carrier_facilities if facility.ground and facility.role != "air gateway")
    pair = endpoint_pair(start, end, ground, direct, 85, 1.20) if direct >= 65 else ()
    if pair:
        first, last = pair
        stops = (first, *compatible_hub(start, end, first, last, ground, direct), last)
        points = (start, *(facility.position for facility in stops), end)
        return Route(stops, (surface_leg(points, roads),), "Illustrative surface route")

    leg = surface_leg((start, end), roads)
    if direct < 65:
        return Route((), (leg,), "Local trip. No intermediate facilities inferred.")
    return Route((), (leg,), "No eligible facility pair in the documented snapshot for this lane.")
