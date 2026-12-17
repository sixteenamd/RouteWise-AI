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
from src.education.assistant_scenarios import EARLIER, Scenario, prepare_turn, missing_details, prediction
from src.education.deadline import LIKELY, arrival_window, assess_deadline, deadline_note
from src.education.demo_history import AS_OF
from src.education.prediction import (
    cheapest_details, option_key, price_matches, quote_service_key, rank_options, service_name,
)
from src.education.prediction_workflow import (
    duration_comparison, evaluation_text, explanation_context, explore_duration, reviewed_report, workflow_focus,
)
from src.education.pricing import option_estimate, price_label
from src.education.tracking import tracking_records

HISTORY = {*local.HISTORY_INTENTS, "similar", "history", "cost", "actual_transit", "transit_comparison",
           "most_used", "spending", "tracking", "missed_customer_deadlines", "carrier_performance"}
DECISIONS = {"recommendation", "customer_deadline", "pricing", "prediction", "snow", "weather_scenario", "lowest_risk"}
CARRIER = re.compile(r"\b(usps|ups|fedex)\b", re.I)


@dataclass
class Evidence:
    topic: str
    local_text: str = ""
    facts: dict = field(default_factory=dict)
    sources: list = field(default_factory=list)
    scenario: Scenario | None = None
    report: dict | None = None
    exploration: object = None


def topic_for(question, prior):
    text = question.lower()
    if re.search(r"why .*recommend.*carrier|prioritized? the cheapest", text):
        return "recommendation"
    if re.search(r"predictive model work|choose ridge", text):
        return "prediction_workflow"
    if re.search(r"where .*shipment history|limitations of routewise|improve my shipping recommendations|mae and rmse|how accurate are your", text):
        return "general"
    if re.search(r"model evaluation|evaluation metrics|r.squared|r²|real.world data|real (?:shipment|carrier) data|improve (?:its )?predictive accuracy|"
                 r"overfitting|underfitting|hyperparameter|data leakage|logistic regression|classification metrics", text):
        return "general"
    if "prediction intervals" in text or workflow_focus(text) == "models":
        return "prediction_workflow"
    if local.weather_scenario(text) and re.search(r"\b(simulate|model|scenario)\b", text):
        return "weather_scenario"
    if EARLIER.search(text):
        return "customer_deadline"
    if re.search(r"(best|performed|performance|fastest).*recorded history|carrier.*performed best", text):
        return "carrier_performance"
    if "severe weather" in text or ("what if" in text and ("storm" in text or "weather" in text)):
        return "weather_scenario"
    if CARRIER.search(text) and re.search(r"better|instead|what about|how about|versus|\bvs\b", text):
        return prior if prior in HISTORY else "recommendation"
    if re.search(r"which (?:carrier|service|option)|cost of this shipment|(?:carrier|service) should|"
                 r"what .*choose|money were|what.*suggest|worth (?:the |paying)|everything we discussed|"
                 r"my options|reduce my shipping costs\??$|compare (?:the )?(?:carriers|services)", text):
        return "recommendation"
    return local.offline_intent(question, prior)


def decision(shipment, result, quotes):
    options = result["options"]
    ranked, reason = rank_options(options, quotes, shipment, result["speed"])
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
                winner=service_name(*option_key(ranked[0])) if ranked else None, reason=reason, services=services,
                ranking=[service_name(*option_key(o)) for o in ranked],
                within_window=[service_name(*option_key(o)) for o in options if shipment.get("deliver_by")
                               and assess_deadline(o["window"], shipment["deliver_by"])[0] == LIKELY])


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
            store=None, scenario=None, confirmations=None, loader=None, previous_question="", model="ridge", alerts=None, note="", conditions=()):
    """Fixed dispatch with validated operation names. No arguments are taken from model output."""
    if topic not in (*local.INTENTS, "carrier_performance") or not isinstance(question, str) or len(question) > 1000:
        raise ValueError("Unsupported assistant operation")
    scenario = scenario or Scenario()
    if result and result.get("shipment") != shipment:
        result = None
    ev = Evidence(topic, facts={"tool": topic})
    if topic in HISTORY:
        history_tool(ev, store, question, shipment)
        return ev
    if topic not in ("weather", "usps", "prediction_workflow") and not teaching(question):
        try:
            scenario, topic = prepare_turn(question, topic, scenario, shipment)
        except (ValueError, OverflowError):
            return Evidence(topic, "A valid date matters for comparing arrival windows. Can you give it as YYYY-MM-DD?")
        except ArithmeticError:
            return Evidence(topic, "What is the resulting packed weight in pounds? I need a positive weight for the comparison.")
        ev.topic, ev.facts["tool"] = topic, topic
    if (topic == "general" and not teaching(question)
            and (shipment or scenario.fields) and not re.search(r"\b(?:quotes?|rates?|history|website|policy|policies)\b", question, re.I)
            and (prior in DECISIONS or re.search(r"\b(?:this parcel|my shipment|arrive|send it|rush|gift|on time|"
                                                r"drop.off|expedite|ship it|ship this|cutoff)\b", question, re.I))):
        topic = ev.topic = ev.facts["tool"] = "recommendation"
    if topic in DECISIONS or topic == "prediction_workflow":
        parcel = scenario.parcel(shipment)
        missing = missing_details(parcel, topic, scenario.offset)
        if "fedex" in question.lower():
            ev.facts["asked_about"] = "FedEx"
        if missing and topic != "prediction_workflow":
            return clarify(ev, scenario, missing)
        if not missing:
            if scenario.fields or scenario.detached:
                if any(parcel.get(key) != (shipment or {}).get(key) for key in parcel
                       if key not in ("priority", "deliver_by")):
                    quotes = ()
            # Mode is required by form validation but never enters either model. No quotes match an incomplete draft.
            parcel.setdefault("mode", "Personal")
            if "priority" not in parcel:
                parcel["priority"] = scenario.priority or "Balanced"
                if not scenario.priority:
                    ev.facts["illustrative_priority"] = True
            result, problem = prediction(parcel, result, (confirmations or {}) | scenario.confirmations, quotes,
                                         **({"loader": loader} if loader else {}))
            if problem and topic != "prediction_workflow":
                return clarify(ev, scenario, [], problem)
            shipment = parcel
            if topic == "prediction_workflow" and scenario.weather and result:
                result = result | {"weather": scenario.weather}
        if topic in DECISIONS and result:
            return advise(ev, question, scenario, shipment, result, quotes)
    current_parcel = re.search(r"\b(my|this) (shipment|parcel|package)\b", question, re.I)
    if shipment and topic == "general" and current_parcel:
        ev.facts["shipment"] = {k: shipment[k] for k in ("priority", "weight", "length", "width", "height")
                                if k in shipment}
    if topic in ("prediction_workflow", "general"):
        ev.sources = retrieve(question, previous_question)
    comparison = None
    if topic == "prediction_workflow":
        focus = workflow_focus(question) or ("interval" if "interval" in question.lower() else "workflow")
        ev.report = reviewed_report()
        if focus == "models":
            comparison = duration_comparison(shipment, result)
            ev.exploration = comparison[model == "random_forest"]
        else:
            ev.exploration = explore_duration(shipment, result, model)
        ev.facts.update(explanation_context(focus, ev.report, ev.exploration))
    if topic != "general":
        ev.local_text = local.answer(
            topic, question, records=[], shipment=shipment, result=result, quotes=quotes, alerts=alerts or {},
            usps_note=note, predict=None, prediction_report=ev.report, exploration=ev.exploration,
            comparison=comparison, conditions=conditions)
    if not ev.local_text:
        ev.topic, ev.local_text = offline_shipping_guidance.guide(question, prior, shipment, quotes, guaranteed)
        if ev.sources and ev.topic not in ("rates", "shipment"):
            source = ev.sources[0]
            ev.local_text = f"{source.title} · {source.section}\n{source.text}"
    if topic == "general":
        teaching_answer(ev, question)
    if topic == "prediction_workflow":
        ev.facts["evaluation"] = evaluation_text(focus, ev.report, ev.exploration)
        if focus == "interval" and not workflow_focus(question):
            ev.local_text = ev.facts["evaluation"]
        if "interval" in question.lower() and "example" in question.lower():
            ev.facts["example"] = INTERVAL_EXAMPLE
            ev.local_text = INTERVAL_EXAMPLE + "\n\n" + ev.local_text
        if not ev.exploration:
            if ev.local_text.startswith("No current prediction") and "\n\n" in ev.local_text:
                notice, rest = ev.local_text.split("\n\n", 1)
                ev.local_text = rest + "\n\n" + notice
            ev.local_text = ev.local_text.replace(
                "Choose Analyze My Shipment in Shipment Planner to use the reviewed model on a supported shipment.",
                "I can work from ZIPs, weight, dimensions and ship date here if you want a parcel example.")
    if ev.topic == "rates" and shipment:
        ev.facts.update(quote_facts(quotes, shipment, guaranteed))
        ev.facts["priority"] = shipment["priority"]
    if topic in ("weather", "usps", "tracking") or ev.topic == "rates":
        ev.facts["data_boundary"] = "Consult local panel only. No live carrier or verified tracking access."
    return ev


def clarify(ev, scenario, missing, problem=""):
    if ev.topic == "customer_deadline":
        guidance = ("Moving the deadline earlier leaves less buffer. A ground service that looked safe may now "
                    "straddle the deadline. Compare its latest modeled arrival with expedited options before "
                    "paying more. Shipping sooner can also help.")
    elif ev.topic in ("snow", "weather_scenario"):
        guidance = ("Severe weather can widen the delivery window. Compare the disruption scenario with clear "
                    "conditions and allow extra time. This is a stress test, not a live storm alert.")
    elif "FedEx" in ev.facts.get("asked_about", ""):
        guidance = ("FedEx could be a better fit if its window leaves more buffer at a comparable total. "
                    "Compare Ground with expedited service and check the cutoff before paying extra.")
    elif scenario.priority == "Cheapest":
        guidance = ("Trim unused box space without sacrificing protection, then compare complete totals for "
                    "services that meet your deadline. Dimensional weight and surcharges can erase a discount.")
    elif scenario.priority == "Fastest":
        guidance = ("If speed matters most, compare modeled transit time first. Check the latest arrival "
                    "against your deadline and confirm the carrier’s acceptance cutoff before booking.")
    else:
        guidance = ("Start with services whose full arrival window fits your deadline. Then compare complete "
                    "prices on matching terms. A faster service is worth considering when ground leaves little buffer.")
    prompt = problem
    if missing:
        if len(missing) == 1:
            prompt = f"What’s the {missing[0]}? I can use the other details you’ve already provided."
        else:
            prompt = "What are the " + ", ".join(missing[:-1]) + " and " + missing[-1] + "?"
        if any("ZIP" in field for field in missing):
            prompt += " ZIPs only, no street addresses."

    ev.facts.update(missing=missing, limitation=problem, guidance=guidance, follow_up=prompt,
                    requested_priority=scenario.priority, shift_days=scenario.offset)
    ev.local_text = guidance + "\n\n" + prompt
    scenario.pending = ev.topic
    ev.scenario = scenario
    return ev


def service_line(row):
    price = row["eligible_entered_usd"]
    cost = f"entered quote ${price:.2f}" if price is not None else f"educational estimate {row['educational']}"
    return (f"{row['service']} · {row['modeled_days']:.2f} modeled days · "
            f"{' to '.join(row['arrival'])} · {cost} · {row['synthetic_service_risk']:.1%} simulated service risk"
            + (f" · {row['customer_deadline']}" if row["customer_deadline"] else ""))


def advise(ev, question, scenario, parcel, result, quotes):
    """Compare immutable snapshots, including a counterfactual weather scenario when requested."""
    original = parcel.get("deliver_by")
    target = original
    try:
        if scenario.offset is not None:
            target = original + timedelta(days=scenario.offset)
        elif ev.topic == "customer_deadline":
            target = local.hypothetical_deadline(question.lower(), parcel)
        if target and target < parcel["shipping_date"]:
            raise ValueError
    except (ValueError, OverflowError):
        return clarify(ev, scenario, [], "The revised date must be on or after shipping. Which dates should I use?")
    if target != original:
        scenario.fields["deliver_by"] = target
    scenario.pending = ""
    scenario.offset = None
    ev.scenario = scenario
    priority = scenario.priority or parcel["priority"]
    effective = parcel | {"deliver_by": target, "priority": priority}
    if scenario.weather:
        options = [item | {"scenario": item["scenarios"][scenario.weather],
                           "window": arrival_window(parcel["shipping_date"], item["scenarios"][scenario.weather]["interval"])}
                   for item in result["options"]]
        modeled = result | {"options": options}
    else:
        modeled = result
    facts = decision(effective, modeled, quotes)
    ev.facts.update(facts, selected_service=service_name(*result["selected"]),
                    dashboard_weather=result["weather"], comparison_weather=scenario.weather or "Clear")
    lines = []
    ev.facts["package"] = {k: parcel[k] for k in ("weight", "length", "width", "height")}
    ev.facts["shipping_date"] = parcel["shipping_date"].isoformat()
    ev.facts["other_priorities"] = {}
    for alternative in ("Cheapest", "Fastest", "Balanced"):
        if alternative == priority:
            continue
        ranked, reason = rank_options(modeled["options"], quotes, effective | {"priority": alternative}, modeled["speed"])
        leader = service_name(*option_key(ranked[0])) if ranked else None
        ev.facts["other_priorities"][alternative] = dict(leader=leader, reason=reason)
    if scenario.fields or scenario.priority or scenario.weather or scenario.detached:
        ev.facts["hypothetical"] = True
        lines.append("Hypothetical comparison · saved shipment unchanged.")
    if "everything we discussed" in question.lower():
        lines.append("I’d start with the last scenario we explored. If your priority changes, compare these alternatives:")
        for key, value in ev.facts["other_priorities"].items():
            lines.append(f"{key} · {value['leader'] or 'no supported winner'}. {value['reason']}")
    if ev.facts.get("illustrative_priority"):
        lines.append("I’m showing Balanced as an example. Would you prioritize cost or speed instead?")
    if original != target or parcel["priority"] != priority or scenario.weather:
        before = decision(parcel, result, quotes)
        ev.facts["before"] = {key: before[key] for key in ("requested", "priority", "winner", "within_window")}
        changed = "changed" if facts["winner"] != before["winner"] else "unchanged"
        lines.append(f"Before · {before['requested']} · {before['priority']} · {before['winner'] or 'no selection'}. "
                     f"First choice {changed}.")
        if original and target:
            lines.append(f"Services with windows ending by the deadline: {len(before['within_window'])} → "
                         f"{len(facts['within_window'])} of {len(facts['services'])}.")
    name = facts["winner"]
    heading = f"{priority} · {scenario.weather or 'Clear'}" + (f" · by {target}" if target else "")
    lines.append(f"{heading}\n{name or 'No supported winner'}. {facts['reason']}")
    rows = {r["service"]: r for r in facts["services"]}
    show = facts["ranking"][:2]
    if not show:
        show = sorted(rows, key=lambda key: rows[key]["arrival"][-1])[:2]
        lines.append("For reference only, compare the earliest window ends.")
    carriers = {c.lower() for c in CARRIER.findall(question)}
    show.extend(key for key in rows if key.split()[0].lower() in carriers and key not in show)
    lines.extend(service_line(rows[key]) for key in show)
    if len(show) >= 2:
        first, second = (rows[key] for key in show[:2])
        gap = (f"{second['service']} minus {first['service']}: "
               f"{second['modeled_days'] - first['modeled_days']:+.2f} modeled days.")
        ev.facts["gap"] = gap
        lines.append(gap)
    if priority == "Cheapest":
        lines.extend(cheapest_details(modeled["options"], quotes, effective, modeled["speed"]))
    if ev.topic in ("prediction", "weather_scenario", "snow", "lowest_risk", "pricing"):
        wording = "What if " + scenario.weather if scenario.weather else question
        detail = local.answer(ev.topic, wording, shipment=effective, result=modeled, quotes=quotes, records=[],
                              alerts={}, usps_note="", predict=None)
        if detail:
            lines.append(detail)
    if priority == "Cheapest":
        lines.append("Check packed dimensions and compare full fees on the same terms before paying.")
    elif target and not facts["within_window"]:
        lines.append("Try an earlier handoff or a later deadline. Confirm any expedited commitment with the carrier.")
    else:
        lines.append("Check the drop-off cutoff and total charges before booking.")
    lines.append("Synthetic estimates only. Service risk concerns the modeled service deadline, not your requested date.")
    ev.local_text = "\n\n".join(lines)
    return ev


def teaching(question):
    return bool(re.search(r"\b(?:ridge|forest|training|calibration|model|metrics|leakage|classification|"
                          r"regression|overfitting|hyperparameters?|prediction intervals?)\b", question, re.I))


def teaching_answer(ev, question):
    text = question.lower()
    if re.search(r"where .*shipment history", text):
        ev.local_text = "Open My Shipments for saved records, performance and tracking. Demo Mode is a separate fictional history."
    elif "improve my shipping recommendations" in text:
        ev.local_text = ("Start with both ZIPs, packed weight and dimensions, ship date, deadline and priority. "
                         "Comparable all-in quotes improve cost comparisons. Save payments and delivery events to measure outcomes.")
    elif "limitations of routewise" in text:
        ev.local_text = ("The dashboard estimates from synthetic outcomes. Prices can be educational or user-entered, "
                         "routes are illustrative and tracking is manually recorded. Confirm current terms directly with the carrier.")
    elif "mae and rmse" in text:
        ev.local_text = ("MAE averages absolute errors in days. RMSE squares errors before averaging and taking the square root, "
                         "so large misses matter more. " + evaluation_text("metrics", reviewed_report()))
        ev.facts["evaluation"] = ev.local_text
    elif re.search(r"evaluation metrics|model evaluation|classification metrics|how accurate are your", text):
        report = reviewed_report()
        ev.local_text = evaluation_text("metrics", report) + "\n\n" + evaluation_text("risk", report)
        ev.facts["evaluation"] = ev.local_text
    elif re.search(r"real.world data|real (?:shipment|carrier) data|improve (?:its )?predictive accuracy", text):
        ev.local_text = ("First obtain permissioned acceptance times, original promises and observed delivery "
                         "timestamps, including unresolved parcels. Freeze features at acceptance. Fit on earlier "
                         "periods, calibrate separately and test on untouched later lanes and dates. Compare with "
                         "simple baselines, monitor drift and audit coverage before relying on real shipments. "
                         "Today's synthetic evaluation cannot establish real-world accuracy.")
        ev.facts["future_work"] = ev.local_text
    elif re.search(r"r.squared|r²", text):
        ev.local_text = ("R-squared compares squared prediction errors with always predicting the sample mean. "
                         "A negative test score means the baseline did better. The dashboard reports MAE and "
                         "RMSE in days. I don’t have a reviewed R-squared for its holdout.")
    elif "interval" in text and "example" in text:
        ev.local_text = INTERVAL_EXAMPLE
        ev.facts["example"] = INTERVAL_EXAMPLE


INTERVAL_EXAMPLE = ("Illustration only: a 3-day prediction with a 1-day margin gives a 2–4 day interval. "
                    "A 4-day delivery falls inside it. A 5-day delivery falls outside. Coverage counts how "
                    "often this happens over many shipments. No individual arrival is guaranteed.")
