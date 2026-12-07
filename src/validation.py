import math
import re
from datetime import date

SHIPPING_MODES = ("Personal", "Business")
SHIPPING_PRIORITIES = ("Cheapest", "Fastest", "Balanced")
DELIVERY_TYPES = ("Residential", "Commercial")
TENDER_TYPES = ("Drop-off", "Pickup")
DELIVERY_SPEEDS = ("Any speed", "Within 2 calendar days", "Within 5 calendar days")
SHIPPING_PREFERENCE_DEFAULTS = dict(
    destination_type=DELIVERY_TYPES[0], tender=TENDER_TYPES[0], speed=DELIVERY_SPEEDS[0],
)


def validate_shipment(shipment, today=None):
    """Return user-facing validation errors for a shipment."""
    if today is None:
        today = date.today()

    errors = []
    for field, label in (("origin_zip", "Origin"), ("destination_zip", "Destination")):
        if not re.fullmatch(r"[0-9]{5}", shipment[field]):
            errors.append(f"{label} ZIP code must contain exactly five digits.")

    for field, label in (
        ("weight", "Package weight"),
        ("length", "Package length"),
        ("width", "Package width"),
        ("height", "Package height"),
    ):
        value = shipment[field]
        if value is None or not math.isfinite(value) or value <= 0:
            errors.append(f"{label} must be greater than zero.")

    if shipment["shipping_date"] is None or shipment["shipping_date"] < today:
        errors.append("Shipping date must be today or a future date.")
    if shipment["priority"] not in SHIPPING_PRIORITIES:
        errors.append("Choose Cheapest, Fastest, or Balanced for shipping priority.")
    if shipment["mode"] not in SHIPPING_MODES:
        errors.append("Choose Personal or Business for shipping mode.")

    for field, options, label in (
        ("destination_type", DELIVERY_TYPES, "delivery address type"),
        ("tender", TENDER_TYPES, "pickup or drop-off"),
        ("speed", DELIVERY_SPEEDS, "delivery speed"),
    ):
        if shipment.get(field, SHIPPING_PREFERENCE_DEFAULTS[field]) not in options:
            errors.append(f"Choose a supported {label}.")

    return errors
