"""Read-only, allowlisted conversational tools for the educational assistant."""

import re
from collections import Counter

from src.education.advisories import USPS_SOURCE, active_items, fresh
from src.education.analytics import shipment_facts
from src.education.history import search, similar
from src.education.prediction import cheapest_details, recommendation, service_name
from src.education.pricing import option_estimate, price_label

INTENTS = (
    "weather", "usps", "snow", "weather_scenario", "prediction", "recommendation", "similar", "cost", "history",
    "actual_transit", "transit_comparison", "pricing", "most_used", "spending", "tracking", "lowest_risk", "general",
)
STATE_NAMES = dict(zip(
    ("AZ", "CA", "CO", "FL", "GA", "IL", "MA", "NC", "NY", "OH", "TX", "WA"),
    ("arizona", "california", "colorado", "florida", "georgia", "illinois", "massachusetts",
     "north carolina", "new york", "ohio", "texas", "washington"),
))
USPS_UNCHECKED = "Current USPS service status has not been checked."
POSTAL_CARRIER = re.compile(r"\b(?:usps|postal service)\b")
SERVICE_PROBLEM = re.compile(
    r"\b(?:alerts?|advisor(?:y|ies)|delay(?:s|ed|ing)?|late|disruptions?|outages?|problems?|closures?)\b"
)
SCENARIO_TERMS = (
    ("Severe regional disruption", r"\b(?:regional disruption|severe disruption)\b"),
    ("Snowstorm", r"\b(?:snow(?:storm|y|fall)?|blizzard)\b"),
    ("Heavy rain", r"\b(?:rain(?:fall|y)?|downpour)\b"),
    ("Strong winds", r"\b(?:wind(?:y|s)?|gusts?)\b"),
    ("Clear", r"\bclear\b"),
)


def weather_scenario(text):
    return next((scenario for scenario, pattern in SCENARIO_TERMS if re.search(pattern, text.casefold())), None)


def offline_intent(text, prior=None):
    question = text.casefold()
    if POSTAL_CARRIER.search(question) and SERVICE_PROBLEM.search(question) and not re.search(
        r"\b(?:modeled|simulated|synthetic|scenario)\b", question
    ):
        return "usps"
    scenario = weather_scenario(question)
    if scenario and any(word in question for word in ("change", "prediction", "what if", "happens if", "impact",
                                                       "modeled", "synthetic", "scenario")):
        return "snow" if scenario == "Snowstorm" else "weather_scenario"
    if any(word in question for word in ("alert", "weather", "storm", "disruption", "closure")):
        return "weather"
    if "lowest" in question and any(word in question for word in ("risk", "delay", "late")):
        return "lowest_risk"
    if any(word in question for word in ("tracking", "parcel status", "latest scan")):
        return "tracking"
    if any(word in question for word in ("actual", "past")) and any(word in question for word in ("modeled", "simulated")):
        return "transit_comparison"
    if "actual transit" in question or "actually take" in question or "actually took" in question:
        return "actual_transit"
    if "most often" in question or "most used" in question:
        return "most_used"
    if "spent on" in question or "total spend" in question:
        return "spending"
    if re.search(r"\b(?:price|prices|pricing|cost estimate|shipping estimate)\b", question) and any(
        word in question for word in ("estimate", "calculate", "source", "published", "table")
    ):
        return "pricing"
    if any(term in question for term in ("recommend", "best carrier", "cheapest", "fastest")) or (
        "carrier" in question and "faster" in question
    ):
        return "recommendation"
    if any(word in question for word in ("probability", "modeled", "predict", "late", "deadline")):
        return "prediction"
    if any(word in question for word in ("did i pay", "did i spend", "recorded cost", "paid")):
        return "cost"
    if any(word in question for word in ("similar", "same size", "this size", "last time")):
        return "similar"
    if any(word in question for word in ("history", "previous", "prior shipment")):
        return "history"
    return prior if prior in INTENTS and len(question.split()) <= 3 else "general"


def answer(intent, question, *, records, shipment, result, quotes, alerts, usps_note, predict,
           tracking=(), conditions=()):
    if intent == "usps":
        note = f"\nYour saved advisory note is unverified. {usps_note}" if usps_note else ""
        return f"{USPS_UNCHECKED}\n{USPS_SOURCE}{note}"
    if intent == "weather":
        endpoint_weather = []
        for endpoint in conditions:
            forecast = endpoint["forecast"]
            if fresh(forecast) and endpoint["periods"]:
                details = []
                for period in endpoint["periods"]:
                    precip = f"{period['precip']}% precipitation" if period["precip"] is not None else "precipitation unknown"
                    temperature = (f"{period['temperature']}°{period['unit']}"
                                   if period["temperature"] is not None and period["unit"] else "temperature unknown")
                    details.append(f"{period['date']} {period['summary']}, {precip}, {temperature}, "
                                   f"wind {period['wind'] or 'unknown'}")
                endpoint_weather.append(f"{endpoint['side']} ({endpoint['state']}) · {' | '.join(details)} "
                                        f"· retrieved {forecast['retrieved']}")
        active = [snapshot for snapshot in alerts.values() if fresh(snapshot)]
        if not active and not endpoint_weather:
            return "No fresh NWS alert result is available. Check current shipping conditions in Delivery Dashboard."
        messages = []
        for snapshot in active:
            events = [f"{item['event']} in {item['area']} (issued {item['issued']})" for item in active_items(snapshot)]
            messages.append(f"{snapshot['state']} · checked {snapshot['retrieved']} · "
                            + ("; ".join(events[:2]) if events else "no alerts returned"))
        parts = []
        if endpoint_weather:
            parts.append("Official NWS endpoint forecasts\n" + "\n".join(endpoint_weather))
        elif conditions:
            parts.append("An NWS forecast for this shipment date is unavailable.")
        if messages:
            parts.append("Official NWS statewide alerts\n" + " | ".join(messages))
        return "\n".join(parts) + "\nThese advisories do not change the synthetic prediction."
    if intent == "pricing":
        available = [(option, estimate) for option in result["options"]
                     if (estimate := option_estimate(option))] if result else []
        if not available:
            return "No educational price estimate is available for the current shipment. Use the official carrier calculators."
        lines = ["Educational prices assume standard rectangular parcels. Prices may not be comparable across "
                 "carriers because of different rate dates and fee coverage."]
        for item, estimate in available:
            lines.append(f"{service_name(item['carrier'], item['service'])} · {price_label(estimate)} · "
                         f"{estimate['kind']} · {estimate['bracket']} {estimate['unit']} billable · {estimate['zones']}. "
                         f"{estimate['included']}. {estimate['excluded']}. "
                         f"[Carrier publication dated {estimate['revision']}]({estimate['source']})")
        return "\n".join(lines)
    if intent == "tracking":
        if not tracking:
            return "No tracking records are saved in your private history."
        recorded = [(item, event) for item in tracking for event in item["events"]]
        if not recorded:
            return "Your saved tracking numbers have no recorded events."
        latest, event = max(recorded, key=lambda entry: entry[1]["timestamp"])
        return (f"{event['source']} event for {latest['carrier']} tracking ending {latest['number'][-4:]}. "
                f"{event['status']} at {event['timestamp']}.")
    if intent == "actual_transit":
        if not records:
            return "No shipment is saved in your history."
        facts = shipment_facts(records[0], tracking)
        if facts["actual_days"] is None:
            return "Your latest saved shipment has no usable acceptance and delivery timestamp pair."
        return f"Your latest saved shipment took {facts['actual_days']:.1f} days from recorded acceptance to delivery."
    if intent == "transit_comparison":
        comparisons = []
        for record in records:
            actual = shipment_facts(record, tracking)["actual_days"]
            if actual is not None:
                comparisons.append(f"{service_name(record['carrier'], record['service'])} · "
                                   f"recorded transit {actual:.1f} days · saved synthetic duration {record['duration']:.1f} days")
        return ("From your saved shipments\n" + "\n".join(comparisons[:3]) if comparisons
                else "No saved shipment has both a usable recorded transit time and its modeled duration.")
    if intent == "most_used":
        counts = Counter(row["carrier"] for row in records)
        if not counts:
            return "No shipment is saved in your history."
        high = max(counts.values())
        leaders = ", ".join(carrier for carrier, count in counts.items() if count == high)
        return f"Most-used carrier in your saved records: {leaders}, with {high} shipment(s) each."
    if intent in ("prediction", "recommendation", "snow", "weather_scenario", "lowest_risk"):
        if not result:
            return None if intent == "recommendation" else "Select Analyze My Shipment in Shipment Planner first."
        options = result["options"]
        if intent == "recommendation":
            wording = question.casefold()
            if "cheapest" in wording:
                shipment = shipment | {"priority": "Cheapest"}
            elif "fastest" in wording or "faster" in wording:
                shipment = shipment | {"priority": "Fastest"}
            winner, explanation = recommendation(options, quotes, shipment, result["speed"])
            label = f"{service_name(winner['carrier'], winner['service'])}. " if winner else ""
            lines = [f"Educational comparison. {label}{explanation}"]
            if shipment["priority"] == "Cheapest":
                lines.extend(cheapest_details(options, quotes, shipment, result["speed"]))
            return "\n".join(lines)
        if intent == "lowest_risk":
            best = min(options, key=lambda item: item["scenario"]["delay_risk"])
            return (
                f"{service_name(best['carrier'], best['service'])} has the lowest synthetic "
                f"deadline-miss risk at {best['scenario']['delay_risk']:.1%}. "
                "Each service uses its own simulated deadline."
            )
        requested = "Snowstorm" if intent == "snow" else weather_scenario(question) if intent == "weather_scenario" else None
        if requested and all(requested in option.get("scenarios", {}) for option in options):
            options = [option | {"scenario": option["scenarios"][requested]} for option in options]
        elif requested:
            try:
                options = predict(result, requested)
            except (OSError, ValueError):
                return f"The synthetic comparison for {requested.lower()} is unavailable."
        selected = next(option for option in options if (option["carrier"], option["service"]) == result["selected"])
        normal, scenario = selected["normal"], selected["scenario"]
        difference = (f" Change from clear: {scenario['days'] - normal['days']:+.1f} days and "
                      f"{(scenario['delay_risk'] - normal['delay_risk']) * 100:+.1f} percentage points."
                      if requested else "")
        return (
            f"Synthetic result for {service_name(*result['selected'])}. {scenario['weather']} gives "
            f"{scenario['days']:.1f} days and {scenario['delay_risk']:.1%} deadline-miss risk. "
            f"Clear weather gives {normal['days']:.1f} days and {normal['delay_risk']:.1%} risk. "
            f"The modeled deadline is {selected['deadline']} on your entered calendar.{difference}"
        )
    if intent in ("cost", "history", "similar", "spending"):
        question = question.casefold()
        postal = re.search(r"\b\d{5}\b", question)
        state = next((code for code, name in STATE_NAMES.items() if re.search(rf"\b{name}\b", question)), None)
        carrier = next((name for name in ("USPS", "UPS", "FEDEX")
                        if re.search(rf"\b{name.casefold()}\b", question)), None)
        matches = [row for row in records if not carrier or row["carrier"] == carrier]
        if state:
            matches = [row for row in matches if row["destination_state"] == state]
        if postal:
            matches = search(matches, postal[0])
        if intent == "spending":
            paid = [row["price"] for row in matches if row["price_basis"] == "User-recorded payment"
                    and row["price"] is not None]
            if not paid:
                return "No actual payments are recorded for that request."
            return f"Your recorded payments total ${sum(paid):,.2f} across {len(paid)} saved shipments."
        if intent == "similar":
            if not shipment:
                return "Enter a shipment first so I can compare package dimensions and weight."
            matches = similar(matches, shipment)
        if intent == "cost":
            matches = [row for row in matches if row["price"] is not None]
        if not matches:
            return "No matching record exists in your shipment history."
        output = []
        for row in matches[:3]:
            service = service_name(row["carrier"], row["service"])
            price = f"{row['price_basis']}: ${row['price']:.2f}" if row["price"] is not None else "no price recorded"
            old = row["shipment"]
            output.append(f"{old['shipping_date']} · {old['destination_zip']} · {service} · {price}")
        return "From your shipment history:\n" + "\n".join(output)
    return None
