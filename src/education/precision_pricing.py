"""Shipment-specific educational price evidence, with the v1 reference left reproducible."""
import json
from collections import defaultdict
from datetime import date
from functools import lru_cache
from math import asin, ceil, cos, floor, prod, radians, sin, sqrt
from statistics import mean, median

from src.education.pricing import contiguous_zip_pair, retail_estimate, zip_distance
from src.education.public_data import REFERENCES, census_points, shipping_reference

USPS_ZONES = "https://postalpro.usps.com/national-zone-charts-matrix/ZoneChartsMatrixTechnicalGuide"
FEDEX_ZONES = "https://www.fedex.com/ratetools/RateToolsMain.do?method=SetupFindZones"
UPS_ZONES = "https://www.ups.com/dailyratezones"
FEDEX_CHECKED = "2026-12-08"
# Ground and Express were checked separately in the carrier's public Find Zones form.
FEDEX_LANES = {
    ("90210", "90012"): (2, 2), ("90210", "85004"): (4, 4), ("90210", "94103"): (4, 4),
    ("90210", "80202"): (5, 5), ("90210", "60601"): (7, 7), ("90210", "10001"): (8, 8),
    ("10001", "02108"): (3, 3), ("60601", "75201"): (5, 5), ("98101", "33101"): (8, 8),
}
USPS_BANDS = (50, 150, 300, 600, 1000, 1400, 1800)
GROUPS = ((2, 3, 4), (5, 6), (7, 8))
# Small, independently transcribed tariff excerpt for the 9-lb, zone 5 demonstration.
FEDEX_CELLS = {"2026-04-20": {"GROUND": 2624, "2DAY": 7695}, "2027-01-04": {"GROUND": 2779, "2DAY": 8196}}
EVIDENCE = {"confirmed": "Confirmed zone", "estimated": "Estimated zone",
            "plausible": "Multiple plausible zones", "unknown": "Unknown zone"}


def great_circle(a, b):
    lat, lon = map(radians, a)
    other_lat, other_lon = map(radians, b)
    fraction = sin((lat - other_lat) / 2) ** 2 + cos(lat) * cos(other_lat) * sin((lon - other_lon) / 2) ** 2
    return 7918 * asin(sqrt(min(1, fraction)))


@lru_cache(maxsize=1)
def prefix_groups():
    groups = defaultdict(list)
    for postal, point in census_points().items():
        groups[postal[:3]].append(point)
    return groups


@lru_cache(maxsize=1000)
def prefix_center(prefix):
    points = prefix_groups().get(prefix, ())
    if not points:
        return None
    center = (mean(point[0] for point in points), mean(point[1] for point in points))
    radius = max(great_circle(center, point) for point in points)
    return center, radius


def usps_zone(distance):
    # PostalPro defines zones in whole miles. Round positive distance half up.
    return 1 + sum(floor(distance + 0.5) > ceiling for ceiling in USPS_BANDS)


def postal_zone_evidence(shipment):
    first, last = (shipment[key][:3] for key in ("origin_zip", "destination_zip"))
    endpoints = (prefix_center(first), prefix_center(last))
    if any(value is None for value in endpoints) or any("962" <= p <= "969" for p in (first, last)):
        return "unknown", tuple(range(1, 9)), None
    (origin, start_radius), (destination, end_radius) = endpoints
    distance = great_circle(origin, destination)
    # The spread of Census representatives plus a buffer exposes possible boundaries.
    # This is scenario uncertainty, rather than a guarantee about a USPS centroid.
    radius = start_radius + end_radius + 15 if first != last else 0
    low, high = usps_zone(max(0, distance - radius)), usps_zone(distance + radius)
    return "estimated" if low == high else "plausible", tuple(range(low, high + 1)), round(distance)


@lru_cache(maxsize=1)
def profiles():
    with (REFERENCES / "carrier_precision_v2.json").open(encoding="utf-8") as source:
        data = json.load(source)
    if data["version"] != 2:
        raise ValueError("Unsupported precision pricing profile version.")
    return data


def precise_estimate(shipment, carrier, service, *, confirmed_zone=None, address_type=None):
    """Estimate the dated tariff portion. Checkout charges depend on carrier terms."""
    if address_type not in (None, "residential", "commercial"):
        raise ValueError("Address type must be residential, commercial, or unset.")
    if carrier == "USPS":
        return precise_postal(shipment, service, confirmed_zone)
    if carrier not in ("UPS", "FEDEX") or not contiguous_zip_pair(shipment):
        return None
    distance = zip_distance(shipment)
    length, width, height = sorted((shipment[key] for key in ("length", "width", "height")), reverse=True)
    weight = shipment["weight"]
    if distance is None or not 0 < weight <= 70 or height <= 0 or length > 48 or length + 2 * (width + height) > 105:
        return None
    day = shipment["shipping_date"].isoformat()
    historical = carrier == "UPS"
    profile = profiles()["UPS"] if historical else next((
        profile for name, profile in profiles().items() if name.startswith("FEDEX_")
        and profile["revision"] <= day < profile["coverage_end"]
    ), None)
    if not profile or service not in profile["services"]:
        return None
    dimensional = ceil(prod(max(1, floor(value + 0.5)) for value in (length, width, height)) / profile["retail_divisor"])
    billable = max(ceil(weight), dimensional)
    bands = profile["services"][service].get(str(billable))
    if not bands:
        return None
    example = FEDEX_LANES.get((shipment["origin_zip"], shipment["destination_zip"])) if not historical else None
    # Revalidation is needed after the observed schedule changes.
    checked = example and "2026-12-07" <= day < "2027-01-04"
    zone = confirmed_zone if confirmed_zone is not None else example[service == "2DAY"] if checked else None
    express_ups = historical and service == "2ND_DAY_AIR"
    index = None
    if zone is not None:
        normalized = zone - 200 if express_ups else zone
        index = next((i for i, group in enumerate(GROUPS, 1) if normalized in group), None)
        if index is None:
            raise ValueError("Use a verified zone from the applicable carrier table.")
    low, center, high = bands[index or 0]
    kind = "Historical UPS retail-based range" if historical else "FedEx retail-based estimate"
    if not historical and zone == 5 and billable == 9:
        point = FEDEX_CELLS[profile["revision"]][service]
        low = center = high = point
        kind = "Published FedEx retail estimate"
    grounds = not historical and service == "GROUND"
    included = ("Table includes standard residential, specified delivery-area, and fuel charges" if grounds
                else "Transportation base only")
    unknown = ("Extended-area, pickup, handling, optional and seasonal fees may apply" if grounds else
               "Residential, fuel, delivery-area, pickup, handling and seasonal surcharges are unresolved")
    if address_type == "commercial":
        unknown += "; the commercial terms have not been verified"
    coverage = GROUPS[index - 1] if index else tuple(range(2, 9))
    if low == high and zone is not None:
        coverage = (zone,)
    if express_ups:
        coverage = tuple(200 + n for n in coverage)
    evidence = "confirmed" if zone is not None else "unknown"
    return {
        "low_cents": low, "central_cents": center, "high_cents": high, "fee_cents": None,
        "bracket": str(billable), "unit": "lb", "dimensional_weight_lb": dimensional, "actual_weight_lb": weight,
        "zone": zone, "zone_evidence": evidence, "zone_candidates": list(coverage),
        "zone_source": UPS_ZONES if historical else FEDEX_ZONES,
        "zone_checked_on": FEDEX_CHECKED if checked and confirmed_zone is None else None,
        "zones": zone_label(evidence, coverage, zone),
        "source": profile["source"], "revision": profile["revision"], "pricing_date": day,
        "kind": kind, "pricing_basis": "historic_retail_proxy" if historical else "published_retail_proxy",
        "included": included, "excluded": unknown, "effective": profile.get("effective"),
        "next_effective": profile.get("coverage_end"), "distance_miles": distance,
        "method": ("Independently checked published tariff cell" if low == high else
                   "Median of published prices at this billable weight, rounded to dollars"),
    }


def zone_label(evidence, zones, confirmed):
    if confirmed is not None:
        suffix = f"zone {confirmed}"
        if len(zones) > 1:
            suffix += f" · price bounds use zones {zones[0]}–{zones[-1]}"
        return f"{EVIDENCE[evidence]} · {suffix}"
    if len(zones) == 1:
        return f"{EVIDENCE[evidence]} · {zones[0]}"
    return f"{EVIDENCE[evidence]} · {zones[0]}–{zones[-1]}"


def precise_postal(shipment, service, confirmed_zone):
    item = retail_estimate(shipment, "USPS", service, confirmed_zone=confirmed_zone)
    if item is None:
        return None
    if confirmed_zone is not None:
        evidence, zones, distance = "confirmed", (confirmed_zone,), None
    else:
        evidence, zones, distance = postal_zone_evidence(shipment)
    table = shipping_reference()["retail"][service]["amounts_cents"][item["unit"]]
    row = next(values for key, values in table.items() if float(key) == float(item["bracket"]))
    cents = [row[zone - 1] + item["fee_cents"] for zone in zones]
    dims = [ceil(shipment[key]) for key in ("length", "width", "height")]
    dimensional = ceil(prod(dims) / 139) if prod(dims) > 1728 else None
    return item | {
        "low_cents": min(cents), "central_cents": round(median(cents)), "high_cents": max(cents),
        "estimated_comparison_group": "USPS retail postage", "pricing_date": shipment["shipping_date"].isoformat(),
        "zone": zones[0] if len(zones) == 1 else None,
        "zone_evidence": evidence, "zone_candidates": list(zones), "zone_source": USPS_ZONES,
        "zone_checked_on": None, "zones": zone_label(evidence, zones, confirmed_zone),
        "distance_miles": distance, "dimensional_weight_lb": dimensional, "actual_weight_lb": shipment["weight"],
        "method": "Median published postage across USPS ZIP-prefix scenarios and applicable size fees",
    }
