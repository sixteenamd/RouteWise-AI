import math
import re
from datetime import date

SHIPPING_MODES = ("Personal", "Business")
SHIPPING_PRIORITIES = ("Cheapest", "Fastest", "Balanced")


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

    ship_day = shipment["shipping_date"]
    if type(ship_day) is not date or ship_day < today:
        errors.append("Shipping date must be today or a future date.")
    deadline = shipment.get("deliver_by")
    if deadline is not None:
        if type(deadline) is not date:
            errors.append("Deliver by must be a valid date.")
        elif type(ship_day) is date and deadline < ship_day:
            errors.append("Deliver by cannot be earlier than the shipping date.")
    if shipment["priority"] not in SHIPPING_PRIORITIES:
        errors.append("Choose Cheapest, Fastest, or Balanced for shipping priority.")
    if shipment["mode"] not in SHIPPING_MODES:
        errors.append("Choose Personal or Business for shipping mode.")

    return errors
