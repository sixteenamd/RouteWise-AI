"""Apply the bundled synthetic model to a user's hypothetical shipment."""

from collections import defaultdict
from datetime import date, timedelta

from src.carrier_quotes import compare_quotes
from src.education.deadline import LABELS, LIKELY, UNKNOWN, arrival_window, assess_deadline
from src.education.precision_pricing import precise_estimate
from src.education.pricing import option_estimate, price_label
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
        options.append({
            "carrier": carrier, "service": service, "proxy_date": simulated.isoformat(),
            "deadline": (day + (deadline.date() - simulated)).isoformat(),
            "window": arrival_window(day, disrupted["interval"]),
            "normal": normal, "scenario": disrupted,
        })
    return options


def service_name(carrier, service):
    name = "2nd Day Air" if service == "2ND_DAY_AIR" else service.replace("_", " ").title()
    return f"{'FedEx' if carrier == 'FEDEX' else carrier} {name}"


def quote_service_key(quote):
    carrier = quote.carrier.casefold()
    service = "".join(ch for ch in quote.service.casefold() if ch.isalnum()).removeprefix(carrier)
    return quote.carrier.upper(), service


def modeled_service_key(option):
    return option["carrier"], option["service"].replace("_", "").casefold()


def entered_price_rows(quotes, shipment):
    """An eligible quote has a group even when it is the group's only quote."""
    return [row for row in compare_quotes(quotes, shipment | {"priority": "Cheapest"}) if row.group is not None]


def match_prices(options, rows):
    matched = {}
    for option in options:
        peers = [row for row in rows if quote_service_key(row.quote) == modeled_service_key(option)]
        if peers and len({(row.group, row.quote.total) for row in peers}) == 1:
            matched[option_key(option)] = (peers[0].group, float(peers[0].quote.total))
    return matched


def price_matches(options, quotes, shipment):
    """Map eligible entered totals to modeled services when the match is unambiguous."""
    return match_prices(options, entered_price_rows(quotes, shipment))


def price_options(options, quotes, shipment, speed):
    eligible = [item for item in options if speed is None or item["scenario"]["interval"][1] <= speed]
    keys = {modeled_service_key(item) for item in eligible}
    rows = [row for row in entered_price_rows(quotes, shipment)
            if speed is None or quote_service_key(row.quote) in keys]
    retail = sorted((item for item in eligible if item.get("retail")),
                    key=lambda item: (item["retail"].get("central_cents", item["retail"]["high_cents"]),
                                      item["retail"]["low_cents"]))
    return eligible, rows, retail


def cheapest_details(options, quotes, shipment, speed=None):
    """Describe each price source without comparing prices across sources or terms."""
    if shipment.get("deliver_by"):
        eligible, _, _ = price_options(options, quotes, shipment, speed)
        options, quotes = deadline_candidates(eligible, quotes, shipment)
        if not options:
            return []
    eligible, rows, retail = price_options(options, quotes, shipment, speed)
    groups = defaultdict(list)
    for row in rows:
        groups[row.group].append(row.quote)

    notes = []
    for group, members in groups.items():
        total = min(quote.total for quote in members)
        services = ", ".join(dict.fromkeys(
            quote.service if quote.service.casefold().startswith(quote.carrier.casefold() + " ")
            else f"{quote.carrier} {quote.service}" for quote in members if quote.total == total
        ))
        label = "Lowest eligible entered quote" if len(members) > 1 else "Only eligible entered quote"
        notes.append(f"{label} ({', '.join(group)}): {services} · ${total:.2f}.")

    if retail:
        ranges = "; ".join(f"{service_name(*option_key(item))} {price_label(item['retail'])}" for item in retail)
        notes.append(f"Published USPS retail estimates: {ranges}.")
        if len(retail) > 1:
            notes.append(f"{service_name(*option_key(retail[0]))} has the lowest central estimate within USPS retail postage.")

    for item in eligible:
        estimate = item.get("price_estimate")
        if estimate:
            notes.append(f"{service_name(*option_key(item))} {price_label(estimate)} · {estimate['kind']}.")
    if any(item.get("price_estimate") for item in eligible):
        notes.append("Carrier price ranges differ in schedule dates, coverage, fees or other assumptions. "
                     "Where ranges overlap or charges are unresolved, an overall cheapest service cannot be determined.")

    entered_keys = {quote_service_key(row.quote) for row in rows}
    missing = [service_name(*option_key(item)) for item in eligible
               if modeled_service_key(item) not in entered_keys and not option_estimate(item)]
    if missing:
        notes.append("Price unavailable for " + ", ".join(missing) + ".")
    return notes


def rank_by_preference(options, quotes, shipment, speed):
    priority = shipment["priority"]
    eligible, rows, retail = price_options(options, quotes, shipment, speed)
    if not eligible:
        return [], "None of the simulated intervals fits the desired speed. Try a wider delivery window."
    prices = match_prices(eligible, rows)
    groups = {row.group for row in rows}
    complete = len(prices) == len(eligible) and len(groups) == 1
    if priority == "Cheapest":
        known = [item for item in eligible if option_key(item) in prices]
        matched_keys = {modeled_service_key(item) for item in known}
        all_entered_mapped = all(quote_service_key(row.quote) in matched_keys for row in rows)
        if complete and all_entered_mapped:
            ranked = sorted(eligible, key=lambda item: (prices[option_key(item)][1], item["scenario"]["days"]))
            return ranked, "Lowest comparable user-entered price among the eligible modeled services."
        if rows and any(option_estimate(item) for item in eligible):
            return [], ("No overall Cheapest recommendation. Entered quotes and educational price estimates "
                        "cannot be ranked together. Review the prices within each source.")
        if len(groups) > 1:
            return [], ("No overall Cheapest recommendation. Some entered quotes have different pickup, drop-off, "
                        "or destination conditions. Compare entered totals within each group.")
        if rows:
            if len(known) >= 2 and all_entered_mapped:
                return sorted(known, key=lambda item: prices[option_key(item)][1]), (
                    "Lowest within the comparable user-entered quotes. Other services lack a comparable price."
                )
            return [], "No overall Cheapest recommendation. Comparable entered prices are incomplete."
        if len(retail) >= 2:
            return retail, ("Lowest estimated postage within the published USPS retail evidence only. "
                             "Different price terms and unresolved charges prevent an overall Cheapest result.")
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



def deadline_candidates(options, quotes, shipment):
    """Narrow by model evidence before comparing prices, retaining unmatched quotes as uncertainty."""
    wanted = shipment["deliver_by"]
    feasible = [item for item in options if assess_deadline(item.get("window"), wanted)[0] == LIKELY]
    excluded = {modeled_service_key(item) for item in options if item not in feasible}
    return feasible, [quote for quote in quotes if quote_service_key(quote) not in excluded]


def closest_deadline_options(options, wanted):
    def order(item):
        label, slack = assess_deadline(item.get("window"), wanted)
        return (LABELS.index(label), -slack if slack is not None else 0, item["scenario"]["days"])
    return sorted(options, key=order)


def rank_options(options, quotes, shipment, speed):
    wanted = shipment.get("deliver_by")
    if wanted is None:
        return rank_by_preference(options, quotes, shipment, speed)

    eligible, _, _ = price_options(options, quotes, shipment, speed)
    if not eligible:
        return rank_by_preference(options, quotes, shipment, speed)
    if shipment["priority"] == "Fastest":
        ranked, reason = rank_by_preference(options, quotes, shipment, speed)
        label = assess_deadline(ranked[0].get("window"), wanted)[0]
        return ranked, f"{reason} Requested date {wanted:%b %d}: {label.lower()}."
    feasible, candidate_quotes = deadline_candidates(eligible, quotes, shipment)
    if not feasible:
        alternatives = closest_deadline_options(eligible, wanted)
        leading = alternatives[0]
        label, _ = assess_deadline(leading.get("window"), wanted)
        hint = f" Closest modeled alternative: {service_name(*option_key(leading))} ({label.lower()})." if label != UNKNOWN else ""
        return [], f"No modeled service is likely to meet the requested date {wanted:%b %d}.{hint}"
    ranked, reason = rank_by_preference(feasible, candidate_quotes, shipment, speed)
    if shipment["priority"] == "Balanced" and not entered_price_rows(candidate_quotes, shipment):
        estimated = estimated_balanced(feasible)
        if estimated and len(estimated[0]) == len(feasible):
            ranked, sensitive = estimated
            reason = ("Balances comparable published USPS estimates (50% cost, 30% modeled delivery time, "
                      "20% modeled service-deadline risk)."
                      + (" The ranking can change across the price ranges." if sensitive else ""))
    return ranked, f"Only services whose modeled arrival windows end by {wanted:%b %d} are eligible. {reason}"


def estimated_balanced(options):
    """Rank a strictly compatible educational price group under fixed normalization."""
    groups = defaultdict(list)
    for option in options:
        estimate = option_estimate(option) or {}
        group = estimate.get("estimated_comparison_group")
        if group:
            groups[group].append(option)
    eligible = next((values for values in groups.values() if len(values) >= 2), None)
    if not eligible:
        return None

    cost_low = min(option_estimate(item)["low_cents"] for item in eligible)
    cost_high = max(option_estimate(item)["high_cents"] for item in eligible)
    days_min = min(item["scenario"]["days"] for item in eligible)
    days_max = max(item["scenario"]["days"] for item in eligible)

    def score(item, field):
        cost = option_estimate(item)[field]
        case = item["scenario"]
        return (0.5 * (cost - cost_low) / (cost_high - cost_low or 1)
                + 0.3 * (case["days"] - days_min) / (days_max - days_min or 1)
                + 0.2 * case["delay_risk"])

    ordered = sorted(eligible, key=lambda item: score(item, "central_cents"))
    leading = ordered[0]
    changed = any(score(item, "low_cents") < score(leading, "high_cents") for item in ordered[1:])
    return ordered, changed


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
        options.append({
            "carrier": carrier, "service": service, "proxy_date": historical_day.isoformat(),
            "deadline": (shipping_day + (deadline.date() - historical_day)).isoformat(),
            "window": arrival_window(shipping_day, normal["interval"]),
            "normal": normal, "scenario": normal, "scenarios": {case["weather"]: case for case in cases},
            "retail": precise_estimate(shipment, carrier, service) if carrier == "USPS" else None,
            "price_estimate": precise_estimate(shipment, carrier, service) if carrier != "USPS" else None,
        })
    return options


def option_key(option):
    return option["carrier"], option["service"]
