"""Apply the bundled synthetic model to a user's hypothetical shipment."""

from datetime import date, timedelta
from math import ceil, floor

from src.carrier_quotes import compare_quotes
from src.education.pricing import retail_estimate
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
            matched[option_key(option)] = (peers[0].group, float(peers[0].quote.total))
    return matched


def rank_options(options, quotes, shipment, speed):
    prices = price_matches(options, quotes, shipment)
    complete = len(prices) == len(options) and len({group for group, _ in prices.values()}) == 1
    priority = shipment["priority"]
    eligible = [item for item in options if speed is None or item["scenario"]["interval"][1] <= speed]
    if not eligible:
        return [], "None of the simulated intervals fits the desired speed. Try a wider delivery window."
    if priority == "Cheapest" and complete:
        ranked = sorted(eligible, key=lambda item: (prices[option_key(item)][1], item["scenario"]["days"]))
        return ranked, "Lowest comparable user-entered price among options within the modeled speed preference."
    if priority == "Cheapest":
        known = [item for item in eligible if option_key(item) in prices]
        if len(known) >= 2 and len({prices[option_key(item)][0] for item in known}) == 1:
            ranked = sorted(known, key=lambda item: prices[option_key(item)][1])
            return ranked, "Lowest within the comparable user-entered quotes. Other services lack a comparable price."
        retail = [item for item in eligible if item.get("retail")]
        if len(retail) >= 2:
            ranked = sorted(retail, key=lambda item: (item["retail"]["high_cents"], item["retail"]["low_cents"]))
            return ranked, ("Lowest upper end among available USPS retail estimate ranges. UPS and FedEx "
                            "remain unpriced here. Overlapping ranges can change the cheapest option.")
        return [], "Cheapest needs at least two comparable user-entered prices or published retail ranges."
    if priority == "Fastest":
        ranked = sorted(eligible, key=lambda item: (item["scenario"]["days"], item["scenario"]["delay_risk"]))
        return ranked, "Shortest modeled duration among options within the speed preference."
    max_days = max(item["scenario"]["days"] for item in eligible) or 1
    max_price = max((amount for _, amount in prices.values()), default=1) or 1

    def score(item):
        case = item["scenario"]
        speed_risk = (case["days"] / max_days + case["delay_risk"]) / 2
        return (speed_risk + prices[option_key(item)][1] / max_price) / 2 if complete else speed_risk

    reason = "Balances modeled duration and deadline risk"
    reason += " with comparable user-entered prices." if complete else ". Comparable prices are incomplete, so price was excluded."
    return sorted(eligible, key=score), reason


def recommendation(options, quotes, shipment, speed):
    ranked, reason = rank_options(options, quotes, shipment, speed)
    return next(iter(ranked), None), reason


DASHBOARD_WEATHER = ("Clear", "Heavy rain", "Snowstorm", "Strong winds", "Severe regional disruption")


def evaluate_shipment(models, shipment, origin, destination):
    """Evaluate each supported service under all displayed scenarios in one bundle pass."""
    errors = validate_shipment(shipment)
    if errors:
        raise ValueError(errors[0])
    if origin not in LOCATIONS or destination not in LOCATIONS:
        raise ValueError("The synthetic model does not cover one or both states. Manual quote comparison is still available.")
    shipping_day = shipment["shipping_date"]
    dimensions = tuple(shipment[field] for field in ("length", "width", "height"))
    options = []
    for carrier, service in SERVICE_DAYS:
        historical_day = proxy_date(shipping_day, carrier)
        deadline, cases = predict_scenario(
            models, carrier, service, origin, destination, historical_day,
            shipment["weight"] * 16, dimensions, DASHBOARD_WEATHER, public_profile=True,
        )
        normal = cases[0]
        low, high = normal["interval"]
        options.append({
            "carrier": carrier, "service": service, "proxy_date": historical_day.isoformat(),
            "deadline": (shipping_day + (deadline.date() - historical_day)).isoformat(),
            "window": [(shipping_day + timedelta(days=days)).isoformat() for days in (floor(low), ceil(high))],
            "normal": normal, "scenario": normal, "scenarios": {case["weather"]: case for case in cases},
            "retail": retail_estimate(shipment, carrier, service),
        })
    return options


def option_key(option):
    return option["carrier"], option["service"]
