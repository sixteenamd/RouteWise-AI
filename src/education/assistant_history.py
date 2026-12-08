"""Read-only historical questions. Keep calculations and raw history in the application."""

import re
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean

from src.education.analytics import history_facts, history_insights, present
from src.education.prediction import service_name

HISTORY_INTENTS = ("last_month_spend", "similar_cost", "similar_carriers", "performance", "savings", "in_transit")


def history_intent(text):
    if re.search(r"\b(?:spend|spent|paid|cost)\b", text) and "last month" in text:
        return "last_month_spend"
    if "accurate" in text or "prediction error" in text or "accuracy" in text:
        return "performance"
    if re.search(r"\b(?:still|which|show|how many)\b", text) and "in transit" in text:
        return "in_transit"
    if re.search(r"\b(?:reduce|save|lower|cut)\b", text) and re.search(r"\b(?:shipping|costs|savings)\b", text):
        if "delivery date" not in text and "deadline" not in text and "two days" not in text:
            return "savings"
    if "similar" in text and re.search(r"\b(?:best|carrier|performance)\b", text):
        return "similar_carriers"
    if "similar" in text and re.search(r"\b(?:pay|paid|cost)\b", text):
        return "similar_cost"
    return None


def comparable(records, shipment, question):
    if not shipment:
        return []
    asked_postal = re.search(r"\b\d{5}\b", question)
    postal = asked_postal[0] if asked_postal else "80202" if "denver" in question else shipment["destination_zip"]
    scoped = [row for row in records if row["shipment"]["origin_zip"] == shipment["origin_zip"]
              and row["shipment"]["destination_zip"] == postal
              and abs(row["shipment"]["weight"] - shipment["weight"]) <= 2
              and all(abs(old - new) <= 2 for old, new in zip(
                  sorted(row["shipment"][axis] for axis in ("length", "width", "height")),
                  sorted(shipment[axis] for axis in ("length", "width", "height")),
              ))]
    return scoped


def historical_answer(topic, question, records, tracking, shipment, today=None):
    facts = history_facts(records, tracking)
    if topic == "last_month_spend":
        today = today or date.today()
        month = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        amounts = present([row for row in facts if row["month"] == month], "paid")
        return (f"You recorded ${sum(amounts):,.2f} in shipping payments for {month} across {len(amounts)} shipments."
                if amounts else f"No recorded payments are available for {month}.")
    if topic == "performance":
        errors = present(facts, "absolute_error")
        coverage = present(facts, "interval_covered")
        if not errors:
            return "Record acceptance and delivery timestamps to compare original predictions with recorded transit."
        interval = f" The original interval covered {sum(coverage)} of {len(coverage)} eligible records." if coverage else ""
        return (f"Mean absolute delivery prediction error was {mean(errors):.2f} days across "
                f"{len(errors)} recorded acceptance and delivery pairs.{interval}")
    if topic == "savings":
        return "\n".join(history_insights(records, facts)) or "There is no selected shipment history to analyze."
    if topic == "in_transit":
        active = [row for row in facts if row["stage"] in ("In transit", "Out for delivery")]
        if not active:
            return "No shipments are recorded as in transit or out for delivery."
        return f"{len(active)} shipments are recorded as in transit or out for delivery.\n" + "\n".join(
            f"{row['ship_date']} · {row['destination']} · {service_name(row['carrier'], row['service'])} · {row['stage']}"
            for row in active[:6]
        )
    peers = comparable(records, shipment, question)
    if not peers:
        return "No saved shipment matches the active route and package size within 2 lb and 2 inches per dimension."
    paid = [row for row in peers if row["price_basis"] == "User-recorded payment" and row["price"] is not None]
    if topic == "similar_cost":
        if not paid:
            return f"Found {len(peers)} comparable shipments with no recorded payments."
        row = max(paid, key=lambda item: item["shipment"]["shipping_date"])
        return (f"Your most recent comparable paid shipment was ${row['price']:.2f} on {row['shipment']['shipping_date']} "
                f"with {service_name(row['carrier'], row['service'])}. There are {len(paid)} comparable paid records.")
    by_service = defaultdict(list)
    for row in history_facts(peers, tracking):
        if row["actual_days"] is not None:
            by_service[(row["carrier"], row["service"])].append(row["actual_days"])
    choices = [(key, days) for key, days in by_service.items() if len(days) >= 3]
    if not choices:
        return f"Found {len(peers)} comparable shipments. No service has three timestamped deliveries for comparison."
    lines = [f"{service_name(*key)} · {mean(days):.1f} recorded days · {len(days)} comparable deliveries"
             for key, days in sorted(choices, key=lambda item: mean(item[1]))]
    return "\n".join([f"Recorded transit across {len(peers)} size- and route-matched shipments.", *lines[:5],
                      "Services differ in price and conditions. These observed averages do not establish carrier guarantees."])
