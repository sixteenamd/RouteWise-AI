"""Facts shared by the dashboard methodology and the read-only assistant."""

import re

from src.education.deadline import arrival_window, deadline_note
from src.education.prediction import SYNTHETIC_NOTICE, option_key, service_name
from src.us_prediction.train import ALPHA
from src.us_simulation.lab import load_public_report

MODEL_LABELS = {"ridge": "Ridge regression", "random_forest": "Random forest"}
DELAY_MODEL = "Calibrated logistic regression"
NOMINAL_COVERAGE = 1 - ALPHA
ATTRIBUTION = "RouteWise cannot attribute an individual prediction to a specific input."
INPUTS = (
    "Both models use the carrier and service, origin and destination states, a state-to-state distance proxy, "
    "package weight and dimensions, the simulated acceptance month and weekday, holiday pressure, planned "
    "delivery time, and the selected weather scenario. The risk model also uses hours until the simulated "
    "service deadline."
)
PUBLIC_INPUTS = (
    "Public data helps resolve ZIP areas to states, informs the nominal USPS and FedEx service windows, "
    "and informs the simulator’s seasonal weather mix through archived NOAA storm summaries. "
    "UPS timing, carrier operating days, simulated handling and disruptions, and the shipment outcomes are "
    "assumptions. State reference distance is a proxy. Live forecasts and the carrier map are separate displays."
)
EXCLUDED_INPUTS = (
    "Carrier quotes, the selected shipping preference, your requested Deliver by date, live weather, "
    "and the drawn route do not enter the prediction models."
)
TRAINING = (
    "The simulator generated parcels for 2022–2025. Intake validated fields and dates. Fitting and scoring "
    "used delivered parcels observed by each period’s cutoff. Undelivered and unresolved parcels were excluded. "
    "The 2022 cohort fit the models, 2023 set the interval width and calibrated delay probabilities, "
    "2024 selected the duration model, and the later 2025 holdout measured performance."
)
DURATION = "The delivery-time model estimates elapsed calendar days from simulated acceptance to delivery."
INTERVAL = (
    f"The nominal {NOMINAL_COVERAGE:.0%} interval adds and subtracts a margin based on absolute errors in the "
    "2023 synthetic calibration set, with the lower end floored at zero. Its observed coverage is measured "
    "across held-out synthetic deliveries. It does not give the chance that this particular real shipment "
    "arrives within the window."
)
RISK = (
    f"{DELAY_MODEL} estimates how often simulated delivered parcels with similar inputs miss their own "
    "modeled service deadline. A second logistic fit uses the 2023 cohort to adjust the raw scores into "
    "probabilities. That risk does not measure the chance of missing your Deliver by date. "
    "RouteWise assesses your requested date separately against the modeled arrival window."
)
FOCUS_LABELS = {
    "workflow": "Training and evaluation",
    "inputs": "Inputs and assumptions",
    "models": "Why the duration model was selected",
    "interval": "What the interval covers",
    "risk": "What the delay risk measures",
}


def reviewed_report():
    try:
        return load_public_report()
    except (OSError, ValueError):
        return None


def workflow_focus(text):
    question = text.casefold()
    if re.search(r"\b(?:ridge|random forest|model selection|which model)\b", question):
        return "models"
    if re.search(r"\b(?:interval|margin of error)\b", question) and not re.search(
        r"\b(?:price|pricing|cost)\b", question
    ):
        return "interval"
    if re.search(r"\b(?:delay|deadline.miss) risk\b", question) and re.search(
        r"\b(?:how|interpret|explain|mean|calculated|estimated|what (?:does|is))\b", question
    ):
        return "risk"
    if re.search(r"\b(?:inputs?|features?|assumptions?|shipment details|affect(?:ed)?|attribution)\b", question) and re.search(
        r"\b(?:model|predict\w*|estimat\w*)\b", question
    ):
        return "inputs"
    if re.search(r"\b(?:prediction workflow|how (?:was|were|is|are) .*train\w*|how (?:did|does|was|is) .*predict\w*|how .*predict .*delivery)\b", question):
        return "workflow"
    return None


def current_case(shipment, result):
    """Read the saved dashboard scenario. Stale selections cannot supply a prediction."""
    if not shipment or not result or result.get("shipment") != shipment:
        return None
    option = next((item for item in result.get("options", ()) if option_key(item) == result.get("selected")), None)
    if option is None:
        return None
    case = option.get("scenarios", {}).get(result.get("weather"), option.get("normal"))
    return (option, case) if case else None


def duration_rows(report):
    duration = report["objectives"]["duration"]
    active = report["duration_model"]
    other = duration["other_duration_model"]
    return [(active, duration["holdout"]), (other["name"], other)]


def evaluation_text(focus, report):
    if focus in ("workflow", "inputs"):
        return TRAINING if focus == "workflow" else " ".join((INPUTS, PUBLIC_INPUTS, EXCLUDED_INPUTS, ATTRIBUTION))
    if report is None:
        definition = {"models": DURATION, "interval": INTERVAL, "risk": RISK}[focus]
        return f"{definition} The reviewed model report is unavailable."
    duration, delay = (report["objectives"][key] for key in ("duration", "delay"))
    if focus == "models":
        (active, final), (other, alternative) = duration_rows(report)
        selection = report["selection_mae_days"]
        return (
            f"{MODEL_LABELS[active]} was selected because its 2024 synthetic selection MAE was lower "
            f"({selection[active]:.3f} vs {selection[other]:.3f} days for {MODEL_LABELS[other]}). "
            f"On the separate 2025 synthetic holdout, MAE was {final['mae_days']:.3f} and "
            f"{alternative['mae_days']:.3f} days respectively. MAE is the average absolute error in days. "
            f"{MODEL_LABELS[other]} has evaluation results only. The reviewed app bundle does not contain "
            f"its estimator. {DELAY_MODEL} is the separate service-deadline risk model."
        )
    if focus == "interval":
        return (f"{INTERVAL} The active model covered {duration['holdout']['interval_holdout_coverage']:.1%} "
                f"of the 2025 synthetic holdout and {duration['stress']['interval_holdout_coverage']:.1%} "
                "under the shifted synthetic stress test.")
    return (f"{RISK} The 2025 synthetic holdout Brier score was {delay['holdout']['brier']:.3f} "
            f"against {delay['holdout']['baseline_brier']:.3f} for a constant late-rate baseline. "
            f"The stress score was {delay['stress']['brier']:.3f}. "
            "Brier is the mean squared probability error. Lower is better.")


def explain_workflow(focus, shipment, result, report):
    selected = current_case(shipment, result)
    paragraphs = [evaluation_text(focus, report)]
    if focus == "workflow":
        paragraphs.append(f"{DURATION} {INPUTS} {RISK} {ATTRIBUTION}")
    if selected:
        option, case = selected
        low, high = case["interval"]
        name = MODEL_LABELS[report["duration_model"]] if report else "Saved duration model"
        paragraphs.insert(0, f"{service_name(*option_key(option))} · {case['weather']}. "
                          f"{name} estimated {case['days']:.1f} days, with an interval of {low:.1f}–{high:.1f} days "
                          f"and {case['delay_risk']:.1%} modeled service-deadline risk.")
        if focus in ("inputs", "workflow"):
            dimensions = " × ".join(f"{shipment[key]:g}" for key in ("length", "width", "height"))
            paragraphs.append(f"This run used {result['origin']} to {result['destination']}, "
                              f"{shipment['weight']:g} lb, {dimensions} in, and the historical calendar proxy "
                              f"{option['proxy_date']} for shipping on {shipment['shipping_date']}.")
        if focus in ("risk", "interval", "workflow"):
            window = arrival_window(shipment["shipping_date"], case["interval"])
            note = f" Arrival window {window[0]} to {window[1]}."
            if shipment.get("deliver_by"):
                note += f" Requested {shipment['deliver_by']}: {deadline_note({'window': window}, shipment)}."
            paragraphs.append(f"The service’s simulated deadline maps to {option['deadline']}.{note}")
    else:
        paragraphs.insert(0, "No current prediction is available. Choose Analyze My Shipment in Shipment Planner "
                          "to use the reviewed model on a supported shipment.")
    return "\n\n".join([*paragraphs, SYNTHETIC_NOTICE])


def explanation_context(focus, shipment, result, report):
    """Bounded inputs for optional online organization, excluding user text and parcel identifiers."""
    facts = {"focus": focus, "evaluation": "synthetic", "delay_model": DELAY_MODEL,
             "nominal_interval_coverage": NOMINAL_COVERAGE}
    if report:
        facts["duration_model"] = MODEL_LABELS[report["duration_model"]]
    selected = current_case(shipment, result)
    if selected:
        option, case = selected
        facts["selected_scenario"] = {
            "service": service_name(*option_key(option)), "weather": case["weather"],
            "modeled_days": round(case["days"], 1),
            "interval_days": [round(bound, 1) for bound in case["interval"]],
            "modeled_service_deadline_risk": round(case["delay_risk"], 3),
        }
    return facts
