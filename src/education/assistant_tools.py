"""Read-only operations. The caller supplies the viewer's scope, never an account or file argument."""
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import timedelta
from statistics import mean

from src import offline_shipping_guidance
from src.carrier_quotes import compare_quotes
from src.us_simulation.simulator import SERVICE_DAYS
from src.education import assistant as local
from src.education.analytics import history_facts, present
from src.education.assistant_knowledge import retrieve
from src.education.deadline import deadline_note
from src.education.demo_history import AS_OF
from src.education.prediction import (
    option_key, price_matches, quote_service_key, recommendation, service_name,
)
from src.education.prediction_workflow import (
    duration_comparison, explanation_context, explore_duration, reviewed_report, workflow_focus,
)
from src.education.pricing import option_estimate, price_label
from src.education.tracking import tracking_records

HISTORY = {*local.HISTORY_INTENTS, "similar", "history", "cost", "actual_transit", "transit_comparison",
           "most_used", "spending", "tracking", "missed_customer_deadlines", "carrier_performance"}
DECISIONS = {"recommendation", "customer_deadline", "pricing", "prediction", "snow", "weather_scenario", "lowest_risk"}
EARLIER = re.compile(r"\b(one|two|three|four|five|six|seven|\d{1,2}) days? (earlier|sooner|later)\b", re.I)
CARRIER = re.compile(r"\b(usps|ups|fedex)\b", re.I)


@dataclass
class Evidence:
    topic: str
    local_text: str = ""
    facts: dict = field(default_factory=dict)
    sources: list = field(default_factory=list)
    hypothetical: object = None
    report: dict | None = None
    exploration: object = None


def topic_for(question, prior):
    text = question.lower()
    if workflow_focus(text) == "models":
        return "prediction_workflow"
    if local.weather_scenario(text) and re.search(r"\b(simulate|model|scenario)\b", text):
        return "weather_scenario"
    if EARLIER.search(text):
        return "customer_deadline"
    if re.search(r"(best|performed|performance|fastest).*recorded history|carrier.*performed best", text):
        return "carrier_performance"
    if "severe weather" in text and "options" in text:
        return "weather_scenario"
    if CARRIER.search(text) and re.search(r"better|instead|what about|how about|versus|\bvs\b", text):
        return prior if prior in HISTORY else "recommendation"
    if "cost of this shipment" in text or "which carrier would be better" in text:
        return "recommendation"
    return local.offline_intent(question, prior)


def deadline_for(question, shipment, previous):
    """Apply a relative change to a copy. Do not guess a missing requested date."""
    earlier = EARLIER.search(question)
    if earlier:
        start = previous or shipment.get("deliver_by")
        if not start:
            raise ValueError("Which Deliver by date should I start from?")
        value, direction = earlier.groups()
        count = int(value) if value.isdigit() else local.RELATIVE_DAYS[value.lower()]
        date = start + timedelta(days=count if direction.lower() == "later" else -count)
    else:
        date = local.hypothetical_deadline(question.lower(), shipment)
    if date and date < shipment["shipping_date"]:
        raise ValueError("The hypothetical date precedes shipment. Which later date should I use?")
    return date


def decision(shipment, result, quotes):
    options = result["options"]
    winner, reason = recommendation(options, quotes, shipment, result["speed"])
    prices = price_matches(options, quotes, shipment)
    services = []
    for option in options:
        case = option["scenario"]
        key = option_key(option)
        estimate = option_estimate(option)
        services.append(dict(service=service_name(*key), modeled_days=round(case["days"], 2),
                             synthetic_service_risk=round(case["delay_risk"], 3), arrival=option["window"],
                             customer_deadline=deadline_note(option, shipment),
                             educational=price_label(estimate), basis=estimate["kind"] if estimate else None,
                             eligible_entered_usd=prices[key][1] if key in prices else None))
    return dict(priority=shipment["priority"], requested=str(shipment.get("deliver_by") or "unset"),
                winner=service_name(*option_key(winner)) if winner else None, reason=reason, services=services)


def quote_facts(quotes, shipment, guaranteed):
    """Map only known labels, never user-supplied service descriptions or qualifications."""
    names = {(carrier, service.replace("_", "").casefold()): service_name(carrier, service)
             for carrier, service in SERVICE_DAYS}
    rows = compare_quotes(quotes, shipment, guaranteed_only=guaranteed)
    groups = {}
    summary = []
    for row in rows[:10]:
        group = groups.setdefault(row.group, len(groups) + 1) if row.group else None
        summary.append(dict(service=names.get(quote_service_key(row.quote), "Other service"),
                            group=group, within_group_rank=row.rank, limitation=row.reason,
                            eligible_entered_usd=float(row.quote.total) if group else None))
    return dict(user_entered=summary, quote_count=len(rows), guaranteed_only=guaranteed)


def history_tool(ev, store, question, shipment):
    try:
        records = store.records()
        tracking = tracking_records(store)
        rows = history_facts(records, tracking)
    except (OSError, ValueError, sqlite3.Error):
        ev.local_text = "Your shipment history is unavailable."
        return
    ev.facts["scope"] = "fictional Summit Goods" if store.demo else "viewer records only"
    if ev.topic == "carrier_performance":
        lines = []
        for carrier in sorted({row["carrier"] for row in rows}):
            times = present([row for row in rows if row["carrier"] == carrier], "actual_days")
            if times:
                lines.append(f"{carrier}: {mean(times):.2f} recorded days across {len(times)} timed deliveries.")
        ev.local_text = "\n".join(lines + ["Different services and lanes limit direct comparisons."]) if lines else (
            "No timestamped deliveries are available to compare carriers.")
    else:
        ev.local_text = local.answer(ev.topic, question, records=records, shipment=shipment, result=None,
                                     quotes=(), alerts={}, usps_note="", predict=None, tracking=tracking,
                                     today=AS_OF if store.demo else None)
    # Only these tools produce strictly aggregate text. Never forward row lists, notes or tracking events.
    if ev.topic in ("spending", "last_month_spend", "performance", "carrier_performance", "most_used"):
        ev.facts["aggregate"] = ev.local_text[:550]
    elif ev.topic in ("tracking", "in_transit"):
        ev.facts["tracking_count"] = len(tracking)
        ev.facts["active"] = sum(row["stage"] in ("In transit", "Out for delivery") for row in rows)
    else:
        ev.facts["record_count"] = len(rows)


def collect(topic, question, *, prior=None, shipment=None, result=None, quotes=(), guaranteed=False,
            store=None, previous_date=None, previous_question="", model="ridge", alerts=None, note="", conditions=()):
    """Fixed dispatch with validated operation names. No arguments are taken from model output."""
    if topic not in (*local.INTENTS, "carrier_performance") or not isinstance(question, str) or len(question) > 1000:
        raise ValueError("Unsupported assistant operation")
    if result and result.get("shipment") != shipment:
        result = None
    ev = Evidence(topic, facts={"tool": topic})
    if topic in HISTORY:
        history_tool(ev, store, question, shipment)
        return ev
    current_parcel = re.search(r"\b(my|this) (shipment|parcel|package)\b", question, re.I)
    if shipment and (topic in DECISIONS or (topic == "general" and current_parcel)):
        ev.facts["shipment"] = {k: shipment[k] for k in ("priority", "weight", "length", "width", "height")
                                if k in shipment}
    if topic in ("prediction_workflow", "general", "pricing", "prediction"):
        ev.sources = retrieve(question, previous_question)
    comparison = None
    if topic == "prediction_workflow":
        focus = workflow_focus(question) or "workflow"
        ev.report = reviewed_report()
        if focus == "models":
            comparison = duration_comparison(shipment, result)
            ev.exploration = comparison[model == "random_forest"]
        else:
            ev.exploration = explore_duration(shipment, result, model)
        ev.facts.update(explanation_context(focus, ev.report, ev.exploration))
    if topic in DECISIONS and result:
        if topic == "customer_deadline":
            try:
                date = deadline_for(question, shipment, previous_date)
            except (ValueError, OverflowError):
                ev.local_text = "Specify a valid Deliver by date on or after shipping before changing it."
                return ev
            if date != shipment.get("deliver_by"):
                ev.hypothetical = date
        elif previous_date and topic == "recommendation":
            ev.hypothetical = previous_date
        if ev.hypothetical and (EARLIER.search(question) or topic == "recommendation"):
            shipment = shipment | {"deliver_by": ev.hypothetical}
        cheapest = re.search(r"\b(cheapest|save money)\b", question, re.I) or local.SHIFT.search(question.lower())
        priority = ("Cheapest" if cheapest else
                    "Fastest" if re.search(r"\bfaste(?:r|st)\b", question, re.I) else shipment["priority"])
        effective = shipment | {"priority": priority}
        if ev.hypothetical:
            effective["deliver_by"] = ev.hypothetical
            ev.facts["hypothetical"] = True
        ev.facts.update(decision(effective, result, quotes))
        ev.facts["selected_service"] = service_name(*result["selected"])
        ev.facts["dashboard_weather"] = result["weather"]
    if topic == "weather_scenario" and "severe weather" in question.lower():
        question = "What if severe regional disruption?"
    if topic != "general":
        def unavailable(*args):
            raise ValueError("Missing precomputed scenario")

        ev.local_text = local.answer(
            topic, question, records=[], shipment=shipment, result=result, quotes=quotes, alerts=alerts or {},
            usps_note=note, predict=unavailable, prediction_report=ev.report, exploration=ev.exploration,
            comparison=comparison, conditions=conditions)
    if not ev.local_text:
        ev.topic, ev.local_text = offline_shipping_guidance.guide(question, prior, shipment, quotes, guaranteed)
        if ev.sources and ev.topic not in ("rates", "shipment"):
            source = ev.sources[0]
            ev.local_text = f"{source.title} · {source.section}\n{source.text}"
    if topic in ("snow", "weather_scenario") and result:
        ev.facts["modeled_scenario"] = ev.local_text
    if topic == "recommendation" and result and CARRIER.search(question):
        names = {name.upper() for name in CARRIER.findall(question)}
        for row in ev.facts["services"]:
            if row["service"].split()[0].upper() in names:
                ev.local_text += (f"\n{row['service']} · {row['modeled_days']} synthetic days · "
                                  f"{row['customer_deadline']} · educational estimate {row['educational']}")
    if ev.hypothetical:
        ev.local_text = f"Hypothetical Deliver by {ev.hypothetical}. Saved shipment unchanged.\n{ev.local_text}"
    if ev.topic == "rates" and shipment:
        ev.facts.update(quote_facts(quotes, shipment, guaranteed))
        ev.facts["priority"] = shipment["priority"]
    if topic in ("weather", "usps", "tracking") or ev.topic == "rates":
        ev.facts["data_boundary"] = "Consult local panel only. No live carrier or verified tracking access."
    return ev
