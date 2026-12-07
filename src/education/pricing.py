"""USPS retail table estimates for ordinary rectangular contiguous-U.S. parcels."""
from datetime import date
from decimal import Decimal
from math import ceil, prod

from src.education.geography import states_for
from src.education.public_data import shipping_reference

NON_CONTIGUOUS = frozenset(("AK", "HI", "AS", "GU", "MP", "PR", "VI"))
NEXT_RATE_CHANGE = date(2027, 1, 17)


def retail_estimate(shipment, carrier, service, *, confirmed_zone=None):
    data = shipping_reference()
    table = data["retail"].get(service) if carrier == "USPS" else None
    if table is None:
        return None
    # A worksheet date is not evidence of historic eligibility. Use the snapshot from acquisition
    # until the next published rate change, with a date qualification on every estimate.
    if not date.fromisoformat(data["compiled_on"]) <= shipment["shipping_date"] < NEXT_RATE_CHANGE:
        return None
    for key in ("origin_zip", "destination_zip"):
        states = states_for(shipment[key])
        if not states or NON_CONTIGUOUS.intersection(states):
            return None
    dims = sorted((ceil(shipment[key]) for key in ("length", "width", "height")), reverse=True)
    length, width, height = dims
    size = length + 2 * (width + height)
    # Oversized and irregular parcels are outside this estimate.
    if size > 108 or shipment["weight"] > 70:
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
    }


def price_label(price):
    if not price:
        return "Unavailable"
    first, last = (price[key] for key in ("low_cents", "high_cents"))
    return f"${first / 100:.2f}" if first == last else f"${first / 100:.2f}–${last / 100:.2f}"
