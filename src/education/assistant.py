"""Read-only, allowlisted conversational tools for the educational assistant."""

import re

from src.education.advisories import USPS_SOURCE, active_items, fresh
from src.education.history import search, similar
from src.education.prediction import recommendation, service_name

INTENTS = ("weather", "usps", "snow", "prediction", "recommendation", "similar", "cost", "history", "general")
STATE_NAMES = dict(zip(
    ("AZ", "CA", "CO", "FL", "GA", "IL", "MA", "NC", "NY", "OH", "TX", "WA"),
    ("arizona", "california", "colorado", "florida", "georgia", "illinois", "massachusetts",
     "north carolina", "new york", "ohio", "texas", "washington"),
))


def offline_intent(text, prior=None):
    question = text.casefold()
    if "usps" in question and any(word in question for word in ("alert", "disruption", "outage", "service")):
        return "usps"
    if "snow" in question and any(word in question for word in ("change", "prediction", "what if", "impact")):
        return "snow"
    if any(word in question for word in ("alert", "weather", "storm", "disruption", "closure")):
        return "weather"
    if any(word in question for word in ("probability", "modeled", "predict", "late", "deadline")):
        return "prediction"
    if "recommend" in question or "best carrier" in question:
        return "recommendation"
    if any(word in question for word in ("similar", "same size", "this size", "last time")):
        return "similar"
    if any(word in question for word in ("did i pay", "did i spend", "recorded cost", "paid")):
        return "cost"
    if any(word in question for word in ("history", "previous", "prior shipment")):
        return "history"
    return prior if prior in INTENTS and len(question.split()) <= 3 else "general"


def answer(intent, question, *, records, shipment, result, quotes, alerts, usps_note, predict):
    if intent == "usps":
        note = f" Your unverified advisory note says: {usps_note}" if usps_note else ""
        return f"USPS advisories have to be checked on the official page: {USPS_SOURCE}.{note}"
    if intent == "weather":
        active = [snapshot for snapshot in alerts.values() if fresh(snapshot)]
        if not active:
            return "No fresh NWS alert result is available. Run the current conditions check in Predict delivery."
        messages = []
        for snapshot in active:
            events = [f"{item['event']} in {item['area']} (issued {item['issued']})" for item in active_items(snapshot)]
            messages.append(f"{snapshot['state']} · checked {snapshot['retrieved']} · "
                            + ("; ".join(events[:2]) if events else "no alerts returned"))
        return "Official NWS state-level context. It cannot establish a parcel delay. " + " | ".join(messages)
    if intent in ("prediction", "recommendation", "snow"):
        if not result:
            return None if intent == "recommendation" else "Run Predict delivery to ask about this shipment."
        options = result["options"]
        if intent == "recommendation":
            winner, explanation = recommendation(options, quotes, shipment, result["speed"])
            label = f"{service_name(winner['carrier'], winner['service'])}. " if winner else ""
            return f"Educational comparison. {label}{explanation}"
        if intent == "snow":
            try:
                options = predict(result, "Snowstorm")
            except (OSError, ValueError):
                return "The synthetic snowstorm comparison is unavailable."
        selected = next(option for option in options if (option["carrier"], option["service"]) == result["selected"])
        normal, scenario = selected["normal"], selected["scenario"]
        return (
            f"Synthetic result for {service_name(*result['selected'])}. {scenario['weather']} gives "
            f"{scenario['days']:.1f} days and {scenario['delay_risk']:.1%} deadline-miss risk. "
            f"Clear weather gives {normal['days']:.1f} days and {normal['delay_risk']:.1%} risk. "
            f"The modeled deadline is {selected['deadline']} on your entered calendar."
        )
    if intent in ("cost", "history", "similar"):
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
