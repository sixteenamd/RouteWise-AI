"""Customer deadlines evaluated against synthetic arrival intervals."""

from datetime import date, timedelta
from math import ceil, floor

LIKELY = "Likely to meet deadline"
UNCERTAIN = "Uncertain"
UNLIKELY = "Unlikely to meet deadline"
UNKNOWN = "Insufficient evidence"
LABELS = (LIKELY, UNCERTAIN, UNLIKELY, UNKNOWN)
METHOD = ("The deadline is the end of the requested calendar date at the destination. "
          "RouteWise compares it with the synthetic arrival window in calendar days. "
          "A window ending by that date is likely, a window spanning it is uncertain, "
          "and a window starting later is unlikely. Missing windows mean insufficient evidence. "
          "These labels do not estimate a probability or establish a carrier commitment.")


def arrival_window(shipping_date, interval):
    low, high = interval
    return [(shipping_date + timedelta(days=offset)).isoformat() for offset in (floor(low), ceil(high))]


def assess_deadline(window, requested):
    """Return an interval label and signed days from its upper end to the deadline."""
    try:
        first, last = map(date.fromisoformat, window)
        if first > last:
            return UNKNOWN, None
        slack = (requested - last).days
    except (TypeError, ValueError):
        return UNKNOWN, None
    return (LIKELY if slack >= 0 else UNLIKELY if first > requested else UNCERTAIN), slack


def deadline_note(option, shipment):
    requested = shipment.get("deliver_by")
    if not requested:
        return ""
    label, slack = assess_deadline(option.get("window") if option else None, requested)
    if slack is None:
        return label
    return f"{label} · {slack:+d} calendar days of slack to the modeled window end"


def observed_deadline_status(shipment, actual_date):
    """Use only recorded destination-local delivery dates as observed outcomes."""
    planned = shipment.get("deliver_by")
    if planned and actual_date:
        return "Met" if actual_date <= planned else "Missed"
    return "Outcome unknown" if planned else "No requested deadline"
