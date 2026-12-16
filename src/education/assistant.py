"""Read-only, allowlisted conversational tools for the educational assistant."""

import re
from collections import Counter
from datetime import date, timedelta

from src.education.advisories import USPS_SOURCE, active_items, fresh
from src.education.analytics import shipment_facts
from src.education.assistant_history import HISTORY_INTENTS, historical_answer, history_intent
from src.education.deadline import arrival_window, deadline_note, observed_deadline_status
from src.education.history import search, similar
from src.education.prediction import (
    cheapest_details, price_matches, recommendation, service_name,
)
from src.education.prediction_workflow import explain_workflow, workflow_focus
from src.education.pricing import option_estimate, price_label

INTENTS = (
    "weather", "usps", "snow", "weather_scenario", "prediction", "prediction_workflow", "recommendation", "similar", "cost", "history",
    *HISTORY_INTENTS, "customer_deadline", "missed_customer_deadlines", "actual_transit", "transit_comparison", "pricing", "most_used", "spending", "tracking", "lowest_risk", "general",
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


WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
RELATIVE_DAYS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
BY_DATE = re.compile(r"\b(?:by|before)\s+(\d{4}-\d{2}-\d{2}|" + "|".join(WEEKDAYS) + r")\b")
SHIFT = re.compile(r"\b(?:back|later by|out by)\s+(\d{1,2}|one|two|three|four|five|six|seven)\s+days?\b")


def hypothetical_deadline(question, shipment):
    shift = SHIFT.search(question)
    explicit = BY_DATE.search(question)
    saved = shipment.get("deliver_by")
    shipping_day = shipment["shipping_date"]
    if shift:
        if not saved:
            raise ValueError("Set a Deliver by date before asking how moving it would change your options.")
        value = shift[1]
        return saved + timedelta(days=RELATIVE_DAYS[value] if value in RELATIVE_DAYS else int(value))
    if explicit:
        value = explicit[1]
        try:
            wanted = (shipping_day + timedelta(days=(WEEKDAYS.index(value) - shipping_day.weekday()) % 7)
                      if value in WEEKDAYS else date.fromisoformat(value))
            if "before " in explicit[0]:
                wanted -= timedelta(days=1)
        except (OverflowError, ValueError):
            raise ValueError("Use a valid requested date, for example an ISO date.") from None
        if wanted < shipping_day:
            raise ValueError("The requested delivery date must be on or after shipping.")
        return wanted
    return saved


def weather_scenario(text):
    return next((scenario for scenario, pattern in SCENARIO_TERMS if re.search(pattern, text.casefold())), None)


def offline_intent(text, prior=None):
    question = text.casefold()
    focus = workflow_focus(question)
    if focus == "metrics":
        return "prediction_workflow"
    history_topic = history_intent(question)
    if history_topic:
        return history_topic
    if not focus and POSTAL_CARRIER.search(question) and SERVICE_PROBLEM.search(question) and not re.search(
        r"\b(?:modeled|simulated|synthetic|scenario)\b", question
    ):
        return "usps"
    scenario = weather_scenario(question)
    if scenario and any(word in question for word in ("change", "prediction", "what if", "happens if", "impact",
                                                       "modeled", "synthetic", "scenario")):
        return "snow" if scenario == "Snowstorm" else "weather_scenario"
    if focus:
        return "prediction_workflow"
    if re.search(r"\b(?:shipments|packages)\b", question) and re.search(
        r"\b(?:missed|did not meet|didn't meet)\b", question
    ) and re.search(r"\b(?:deadline|requested delivery date)\b", question):
        return "missed_customer_deadlines"
    if BY_DATE.search(question) or SHIFT.search(question) or re.search(
        r"\b(?:my deadline|requested delivery|requested date|deliver by|delivery date|expedited service)\b", question
    ):
        return "customer_deadline"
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
           tracking=(), conditions=(), today=None, prediction_report=None, exploration=None, comparison=None):
    if intent == "prediction_workflow":
        return explain_workflow(workflow_focus(question) or "workflow", shipment, result,
                                prediction_report, exploration, comparison)
    if intent in HISTORY_INTENTS:
        return historical_answer(intent, question.casefold(), records, tracking, shipment, today)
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
            return ("No fresh NWS alert result is available. Allow a buffer if the shipment is time-sensitive. "
                    "I can compare a snowstorm, heavy rain or severe disruption with clear conditions as "
                    "a hypothetical scenario. Which would help?")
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
    if intent == "missed_customer_deadlines":
        missed = [row for row in records if observed_deadline_status(row["shipment"], row.get("actual_delivery")) == "Missed"]
        if not missed:
            return "No saved destination-local delivery date shows a missed customer deadline. Unrecorded outcomes remain unknown."
        return "Recorded customer deadlines missed:\n" + "\n".join(
            f"{row['shipment']['destination_zip']} · {service_name(row['carrier'], row['service'])} · "
            f"requested {row['shipment']['deliver_by']} · delivered {row['actual_delivery']}"
            for row in missed
        )
    if intent == "customer_deadline":
        if not shipment or not result:
            return "Moving the deadline earlier leaves less buffer and can rule out cheaper ground services. What is the original delivery date?"
        wording = question.casefold()
        try:
            requested = hypothetical_deadline(wording, shipment)
        except (OverflowError, ValueError) as error:
            return str(error)
        if requested is None:
            return "The service deadline is separate from your requested date. Which date should the package arrive by?"
        shifted = SHIFT.search(wording) is not None
        priority = "Cheapest" if shifted or "cheapest" in wording or "save money" in wording else shipment["priority"]
        updated = shipment | {"deliver_by": requested, "priority": priority}
        options = result["options"]
        winner, reason = recommendation(options, quotes, updated, result["speed"])
        scope = f"By {requested:%A, %b %d, %Y} (destination local date)."
        label = service_name(winner["carrier"], winner["service"]) + ". " if winner else ""
        parts = [scope, f"{label}{reason}", deadline_note(winner, updated) if winner else ""]
        if priority == "Cheapest":
            parts.extend(cheapest_details(options, quotes, updated, result["speed"]))
        if shifted:
            baseline, _ = recommendation(options, quotes, shipment | {"priority": "Cheapest"}, result["speed"])
            prices = price_matches(options, quotes, shipment)
            old_key = (baseline["carrier"], baseline["service"]) if baseline else None
            new_key = (winner["carrier"], winner["service"]) if winner else None
            old_price, new_price = prices.get(old_key), prices.get(new_key)
            if old_price and new_price and old_price[0] == new_price[0]:
                savings = old_price[1] - new_price[1]
                parts.append(f"Change in comparable entered cost: ${abs(savings):.2f} "
                             f"{'less' if savings > 0 else 'more' if savings < 0 else 'difference'}.")
            else:
                parts.append("Comparable entered prices are insufficient to quantify savings.")
            parts.append("Your saved deadline is unchanged.")
        return "\n".join(part for part in parts if part)
    if intent in ("prediction", "recommendation", "snow", "weather_scenario", "lowest_risk"):
        if not result:
            return None if intent == "recommendation" else "A modeled arrival window depends on the lane and parcel. What are the ZIPs, weight, dimensions and ship date?"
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
        customer = ""
        if shipment and shipment.get("deliver_by"):
            dates = arrival_window(shipment["shipping_date"], scenario["interval"])
            customer = f" Customer deadline {shipment['deliver_by']}: {deadline_note({'window': dates}, shipment)}."
        return (
            f"Synthetic result for {service_name(*result['selected'])}. {scenario['weather']} gives "
            f"{scenario['days']:.1f} days and {scenario['delay_risk']:.1%} deadline-miss risk. "
            f"Clear weather gives {normal['days']:.1f} days and {normal['delay_risk']:.1%} risk. "
            f"The modeled deadline is {selected['deadline']} on your entered calendar.{difference}{customer}"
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
