"""Apply the bundled synthetic model to a user's hypothetical shipment."""

from datetime import date, timedelta
from math import ceil, floor

from src.carrier_quotes import compare_quotes
from src.us_simulation.lab import predict_scenario
from src.us_simulation.simulator import LOCATIONS, SERVICE_DAYS, distance_miles, service_day
from src.validation import validate_shipment

GROUND = tuple(service for service in SERVICE_DAYS if service[1] in ("GROUND_ADVANTAGE", "GROUND"))
EXPEDITED = tuple(service for service in SERVICE_DAYS if service not in GROUND)
SOURCE = "Synthetic RouteWise simulation"
SYNTHETIC_NOTICE = "Synthetic-data simulation — not a validated real-world forecast."


def proxy_date(wanted, carrier):
    if wanted.year == 2025 and wanted <= date(2025, 12, 15) and service_day(wanted, carrier):
        return wanted
    near = date(2025, wanted.month, 28 if (wanted.month, wanted.day) == (2, 29) else wanted.day)
    last = date(2025, 12, 15)
    candidates = (date(2025, 1, 1) + timedelta(days=offset) for offset in range(349))
    return min(
        (day for day in candidates if day <= last and service_day(day, carrier)),
        key=lambda day: (abs((day - near).days), day.weekday() != wanted.weekday()),
    )


def model_comparison(models, shipment, origin, destination, selected, weather):
    errors = validate_shipment(shipment)
    if errors:
        raise ValueError(errors[0])
    if origin not in LOCATIONS or destination not in LOCATIONS:
        raise ValueError("Confirm both modeled states. The bundle covers only the listed states.")
    if selected not in SERVICE_DAYS:
        raise ValueError("Choose a supported carrier and service.")
    day = shipment["shipping_date"]
    dimensions = tuple(shipment[field] for field in ("length", "width", "height"))
    options = []
    for carrier, service in GROUND if selected in GROUND else EXPEDITED:
        simulated = proxy_date(day, carrier)
        deadline, (normal, disrupted) = predict_scenario(
            models, carrier, service, origin, destination, simulated,
            shipment["weight"] * 16, dimensions, ("Clear", weather),
        )
        lower, upper = disrupted["interval"]
        options.append({
            "carrier": carrier, "service": service, "proxy_date": simulated.isoformat(),
            "deadline": (day + (deadline.date() - simulated)).isoformat(),
            "window": [(day + timedelta(days=offset)).isoformat() for offset in (floor(lower), ceil(upper))],
            "normal": normal, "scenario": disrupted,
        })
    return options


def service_name(carrier, service):
    return f"{'FedEx' if carrier == 'FEDEX' else carrier} {service.replace('_', ' ').title()}"


def price_matches(options, quotes, shipment):
    """Use prices only from an existing comparable quote group; avoid ambiguous totals."""
    matched = {}
    prices = compare_quotes(quotes, shipment | {"priority": "Cheapest"})
    for option in options:
        service_key = option["service"].replace("_", "").casefold()
        peers = [
            row for row in prices if row.rank is not None
            and row.quote.carrier.upper() == option["carrier"]
            and "".join(ch for ch in row.quote.service.casefold() if ch.isalnum()).removeprefix(
            row.quote.carrier.casefold()
        ) == service_key
        ]
        if peers and len({(row.group, row.quote.total) for row in peers}) == 1:
            matched[option["carrier"]] = (peers[0].group, float(peers[0].quote.total))
    return matched


def recommendation(options, quotes, shipment, speed):
    prices = price_matches(options, quotes, shipment)
    complete = len(prices) == len(options) and len({group for group, _ in prices.values()}) == 1
    priority = shipment["priority"]
    eligible = [item for item in options if speed is None or item["scenario"]["interval"][1] <= speed]
    if not eligible:
        return None, "None of the simulated intervals fits the desired speed. Try a wider delivery window."
    if priority == "Cheapest" and complete:
        winner = min(eligible, key=lambda item: (prices[item["carrier"]][1], item["scenario"]["days"]))
        return winner, "Lowest comparable user-entered price among options within the modeled speed preference."
    if priority == "Cheapest":
        known = [item for item in eligible if item["carrier"] in prices]
        if len(known) >= 2 and len({prices[item["carrier"]][0] for item in known}) == 1:
            winner = min(known, key=lambda item: prices[item["carrier"]][1])
            return winner, "Lowest within the comparable user-entered quotes. Other services lack a comparable price."
        return None, "A fair cheapest ranking needs at least two comparable user-entered prices."
    if priority == "Fastest":
        winner = min(eligible, key=lambda item: (item["scenario"]["days"], item["scenario"]["delay_risk"]))
        return winner, "Shortest modeled duration among options within the speed preference."
    max_days = max(item["scenario"]["days"] for item in eligible) or 1
    max_price = max((amount for _, amount in prices.values()), default=1) or 1

    def score(item):
        case = item["scenario"]
        speed_risk = (case["days"] / max_days + case["delay_risk"]) / 2
        return (speed_risk + prices[item["carrier"]][1] / max_price) / 2 if complete else speed_risk

    winner = min(eligible, key=score)
    reason = "Balances modeled duration and deadline risk"
    reason += " with comparable user-entered prices." if complete else ". Comparable prices are incomplete."
    return winner, reason
