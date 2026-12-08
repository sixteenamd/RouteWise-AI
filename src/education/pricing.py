"""Educational pricing evidence for ordinary rectangular contiguous-U.S. parcels."""
import json
from datetime import date
from decimal import Decimal
from functools import lru_cache
from math import asin, ceil, cos, floor, prod, radians, sin, sqrt

from src.education.geography import states_for
from src.education.public_data import REFERENCES, census_points, shipping_reference

NON_CONTIGUOUS = frozenset(("AK", "HI", "AS", "GU", "MP", "PR", "VI"))
NEXT_RATE_CHANGE = date(2027, 1, 17)
PRICE_NOTICE = "Educational model estimate · Not a live carrier quote"
ZONE_TOOL = "https://postalpro.usps.com/operations/zone-charts"


def contiguous_zip_pair(shipment):
    for field in ("origin_zip", "destination_zip"):
        states = states_for(shipment[field])
        if not states or NON_CONTIGUOUS.intersection(states):
            return False
    return True


def zip_distance(shipment):
    """Great-circle distance between Census ZCTA reference points, in miles."""
    points = census_points()
    origin = points.get(shipment["origin_zip"])
    destination = points.get(shipment["destination_zip"])
    if origin is None or destination is None:
        return None
    lat, lon = map(radians, origin)
    other_lat, other_lon = map(radians, destination)
    angle = sin((other_lat - lat) / 2) ** 2 + cos(lat) * cos(other_lat) * sin((other_lon - lon) / 2) ** 2
    earth_radius_miles = 3959
    return round(2 * earth_radius_miles * asin(sqrt(min(1, angle))), 1)


def retail_estimate(shipment, carrier, service, *, confirmed_zone=None):
    data = shipping_reference()
    table = data["retail"].get(service) if carrier == "USPS" else None
    if table is None:
        return None
    # A worksheet date is not evidence of historic eligibility. Use the snapshot from acquisition
    # until the next published rate change, with a date qualification on every estimate.
    if not date.fromisoformat(data["compiled_on"]) <= shipment["shipping_date"] < NEXT_RATE_CHANGE:
        return None
    if not contiguous_zip_pair(shipment):
        return None
    dims = sorted((ceil(shipment[key]) for key in ("length", "width", "height")), reverse=True)
    length, width, height = dims
    size = length + 2 * (width + height)
    # Oversized and irregular parcels are outside this estimate.
    if height <= 0 or size > 108 or not 0 < shipment["weight"] <= 70:
        return None
    volume = prod(dims)
    billable = Decimal(str(shipment["weight"]))
    if volume > 1728:
        billable = max(billable, Decimal(ceil(volume / 139)))
    ounces = table["amounts_cents"]["oz"] and billable < 1
    scale = "oz" if ounces else "lb"
    threshold = billable * 16 if ounces else ceil(billable)
    rates = table["amounts_cents"][scale]
    bracket = min((Decimal(key) for key in rates if Decimal(key) >= threshold), default=None)
    if bracket is None and ounces:
        scale, bracket = "lb", Decimal(1)
        rates = table["amounts_cents"][scale]
    if bracket is None:
        return None
    surcharges = table["fees_cents"]
    fees = surcharges["length30"] if length > 30 else surcharges["length22"] if length > 22 else 0
    if volume > 3456:
        fees += surcharges["volume"]
    amounts = next(values for key, values in rates.items() if Decimal(key) == bracket)
    if confirmed_zone is not None:
        if confirmed_zone not in range(1, 9):
            raise ValueError("Use a verified contiguous U.S. postal zone from 1 to 8.")
        amounts = [amounts[confirmed_zone - 1]]
    return {
        "low_cents": min(amounts) + fees, "high_cents": max(amounts) + fees,
        "fee_cents": fees, "bracket": format(bracket, "f"), "unit": scale,
        "zone": confirmed_zone, "source": table["source"], "revision": data["rate_revision"],
        "kind": "Published USPS retail estimate", "pricing_basis": "published_retail",
        "included": "Published size fees where applicable", "excluded": "Optional services and special handling",
        "zones": str(confirmed_zone) if confirmed_zone else "1–8, exact zone unresolved",
        "effective": data["compiled_on"], "next_effective": NEXT_RATE_CHANGE.isoformat(),
    }


@lru_cache(maxsize=1)
def carrier_rate_profiles():
    with (REFERENCES / "carrier_retail_v1.json").open(encoding="utf-8") as source:
        profiles = json.load(source)
    if profiles["version"] != 1:
        raise ValueError("Unsupported carrier rate-profile version.")
    return profiles


def price_estimate(shipment, carrier, service, *, confirmed_zone=None):
    """Return qualified bounds from public retail evidence, without a live lookup."""
    if carrier == "USPS":
        return retail_estimate(shipment, carrier, service, confirmed_zone=confirmed_zone)
    if carrier not in ("UPS", "FEDEX") or not contiguous_zip_pair(shipment):
        return None
    distances = zip_distance(shipment)
    if distances is None:
        return None
    day = shipment["shipping_date"].isoformat()
    profiles = carrier_rate_profiles()
    if carrier == "UPS":
        profile = profiles["UPS"]
    else:
        profile = next((item for name, item in profiles.items() if name.startswith("FEDEX_")
                        and item["revision"] <= day < item["coverage_end"]), None)
        if profile is None:
            return None
    bands = profile["services"].get(service)
    if not bands:
        return None

    length, width, height = sorted((shipment[key] for key in ("length", "width", "height")), reverse=True)
    # Large or nonstandard packages can incur unbounded or unknown additional charges here.
    if not 0 < shipment["weight"] <= 70 or height <= 0 or length > 48 or length + 2 * (height + width) > 105:
        return None
    inches = [max(1, floor(value + 0.5)) for value in (length, width, height)]
    pounds = max(ceil(shipment["weight"]), ceil(prod(inches) / profile["retail_divisor"]))
    upper = next((int(bound) for bound in bands if pounds <= int(bound)), None)
    if upper is None:
        return None
    groups = bands[str(upper)]
    if confirmed_zone is not None:
        zone = confirmed_zone - 200 if carrier == "UPS" and service == "2ND_DAY_AIR" else confirmed_zone
        if zone not in range(2, 9):
            raise ValueError("Choose a zone from the applicable contiguous U.S. carrier table.")
        groups = groups[:1] if zone <= 4 else groups[1:2] if zone <= 6 else groups[2:]
    lower, higher = min(group[0] for group in groups), max(group[1] for group in groups)
    historic = carrier == "UPS"
    grounds = carrier == "FEDEX" and service == "GROUND"
    included = ("Table includes standard residential, specified delivery-area, and fuel charges" if grounds
                else "Transportation base only")
    excluded = ("Extended-area, pickup, special handling and optional charges may still apply" if grounds
                else "Residential, fuel, area, pickup, handling and optional charges are unverified")
    return {
        "low_cents": lower, "high_cents": higher, "fee_cents": None, "bracket": str(pounds), "unit": "lb",
        "zone": confirmed_zone, "zones": ("202–208" if historic and service == "2ND_DAY_AIR" else "2–8")
                 if confirmed_zone is None else f"{confirmed_zone}, grouped tariff band",
        "source": profile["source"], "revision": profile["revision"],
        "kind": "Historical UPS retail-based range" if historic else "FedEx retail-based estimate",
        "pricing_basis": "historic_retail_proxy" if historic else "published_retail_proxy",
        "included": included, "excluded": excluded, "effective": profile.get("effective"),
        "next_effective": profile.get("coverage_end"),
        "distance_miles": distances, "method": "Rounded envelope across published zone and billable-weight bands",
    }


def option_estimate(option):
    return option.get("price_estimate") or option.get("retail")


def estimate_evidence(estimate):
    if not estimate:
        return "No estimate for these inputs"
    return f"{estimate['kind']} · {estimate['bracket']} {estimate['unit']} billable · {estimate['zones']}"


def price_label(price):
    if not price:
        return "Unavailable"
    first, last = (price[key] for key in ("low_cents", "high_cents"))
    return f"${first / 100:.2f}" if first == last else f"${first / 100:.2f}–${last / 100:.2f}"
