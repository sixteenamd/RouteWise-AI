"""Facts shared by the dashboard methodology and the read-only assistant."""

import re
from dataclasses import dataclass
from datetime import date

from skops.io.exceptions import UntrustedTypesFoundException

from src.education.deadline import arrival_window, deadline_note
from src.education.prediction import SYNTHETIC_NOTICE, option_key, service_name
from src.us_prediction.train import ALPHA
from src.us_simulation.lab import (
    load_public_forest, load_public_forest_report, load_public_report, predict_duration_scenario,
)

WORKFLOW_TAB = "Compare prediction models"
MODEL_LABELS = {"ridge": "Ridge regression", "random_forest": "Random forest"}
DURATION_MODEL_KEY = "rw_exploration_duration_model"
FOREST_FALLBACK = "Random forest artifact unavailable. Showing the reviewed Ridge result."
DURATION_METHOD = {
    "ridge": "Ridge combines fitted weights for numeric inputs and encoded categories. "
             "It penalizes large weights during training.",
    "random_forest": "Random forest averages 40 decision trees. Each tree uses rules learned from simulated "
                     "shipments to estimate the elapsed delivery time.",
}
FIXED_SETTINGS = (
    "RouteWise compared two fixed candidates using 2024 selection MAE. Ridge used regularization strength 10 "
    "and the LSQR solver. The forest used 40 trees, a maximum depth of 6, at least 25 training examples per leaf, "
    "and a fixed seed of 4219. The project did not run a hyperparameter search."
)
METRIC_GLOSSARY = {
    "MAE": "Mean absolute error is the average size of a delivery-time miss in days. Lower is better.",
    "RMSE": "Root mean squared error is measured in days and gives large misses more weight. Lower is better.",
    "Interval coverage": "Interval coverage is the share of outcomes inside their predicted intervals.",
    "Brier score": "Brier is mean squared probability error. Lower is better.",
    "Average precision": "Average precision summarizes how well scores rank late cases and depends on their frequency.",
}
DELAY_MODEL = "Calibrated logistic regression"
NOMINAL_COVERAGE = 1 - ALPHA
ATTRIBUTION = "RouteWise cannot attribute an individual prediction to a specific input."
INPUTS = (
    "The duration and risk models use the carrier and service, endpoint states, a state-to-state distance proxy, "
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
    "2023 synthetic calibration set for the selected duration model, with the lower end floored at zero. "
    "Coverage is measured across held-out synthetic deliveries. It does not give the chance that a real shipment "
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
    "metrics": "How to read the evaluation metrics",
    "risk": "What the delay risk measures",
}


def reviewed_report():
    try:
        return load_public_report()
    except (OSError, ValueError):
        return None


def reviewed_forest_report():
    try:
        return load_public_forest_report()
    except (OSError, ValueError):
        return None


def workflow_focus(text):
    question = text.casefold()
    if "walk me through" in question and "prediction" in question:
        return "workflow"
    if "delivery risk" in question:
        return "risk"
    if "how reliable" in question and "prediction" in question:
        return "interval"
    if re.search(r"\b(?:model selection|which model|why .*ridge|why .*random forest|compare (?:the )?models|"
                 r"models? (?:differ|difference|compare)|difference between (?:the )?models)\b", question):
        return "models"
    if re.search(r"\b(?:mae|rmse|brier|average precision|interval coverage|holdout|what do (?:the )?metrics mean|"
                 r"(?:evaluation|model|synthetic) metrics)\b", question):
        return "metrics"
    if re.search(r"\b(?:interval|margin of error)\b", question) and not re.search(
        r"\b(?:price|pricing|cost)\b", question
    ):
        return "interval"
    if re.search(r"\b(?:delay|deadline.miss) risk\b", question) and re.search(
        r"\b(?:how|interpret|explain|mean|calculated|estimated|what (?:does|is))\b", question
    ):
        return "risk"
    if re.search(r"\b(?:inputs?|features?|assumptions?|shipment details|affect(?:ed)?|attribution)\b", question) and re.search(
        r"\b(?:model(?:ed)?|predict\w*|estimat\w*)\b", question
    ):
        return "inputs"
    if re.search(r"\b(?:prediction workflow|model train\w*|how (?:was|were|is|are) .*train\w*|"
                 r"how (?:did|does|was|is) .*predict\w*|how .*predict .*delivery)\b", question):
        return "workflow"
    if re.search(r"\b(?:ridge|random forest)\b", question):
        return "models"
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


@dataclass(frozen=True)
class DurationExploration:
    model: str
    option: dict
    case: dict
    forest_report: dict | None = None
    forest_unavailable: bool = False


def explore_duration(shipment, result, selected_model="ridge"):
    """Evaluate a current shipment without modifying the dashboard result or saved decision."""
    selected = current_case(shipment, result)
    if selected is None:
        return None
    option, case = selected
    if selected_model != "random_forest":
        return DurationExploration("ridge", option, case)
    try:
        trained, report = load_public_forest()
        duration = predict_duration_scenario(
            trained, *option_key(option), result["origin"], result["destination"],
            date.fromisoformat(option["proxy_date"]), shipment["weight"] * 16,
            tuple(shipment[axis] for axis in ("length", "width", "height")), case["weather"],
        )
    except (OSError, ValueError, KeyError, OverflowError, UntrustedTypesFoundException):
        return DurationExploration("ridge", option, case, forest_unavailable=True)
    return DurationExploration("random_forest", option, case | duration, forest_report=report)


def duration_comparison(shipment, result):
    ridge = explore_duration(shipment, result)
    return ridge, explore_duration(shipment, result, "random_forest") if ridge else None


def difference_text(ridge, forest):
    if not ridge or not forest or forest.forest_unavailable:
        return None
    difference = round(forest.case["days"] - ridge.case["days"], 2) or 0.0
    return f"Random forest − Ridge: {difference:+.2f} modeled days for the same shipment, service, and weather."


def duration_rows(report):
    duration = report["objectives"]["duration"]
    active = report["duration_model"]
    other = duration["other_duration_model"]
    return [(active, duration["holdout"]), (other["name"], other)]


def evaluation_text(focus, report, exploration=None):
    if focus in ("workflow", "inputs"):
        return f"{TRAINING} {FIXED_SETTINGS}" if focus == "workflow" else " ".join(
            (INPUTS, PUBLIC_INPUTS, EXCLUDED_INPUTS, ATTRIBUTION)
        )
    if report is None:
        definition = {"models": DURATION, "interval": INTERVAL, "risk": RISK,
                      "metrics": " ".join(METRIC_GLOSSARY.values())}[focus]
        return f"{definition} The reviewed model report is unavailable."
    duration, delay = (report["objectives"][key] for key in ("duration", "delay"))
    if focus == "models":
        (active, final), (other, alternative) = duration_rows(report)
        selection = report["selection_mae_days"]
        return (
            f"{MODEL_LABELS[active]} was selected because its 2024 synthetic selection MAE was lower "
            f"({selection[active]:.3f} vs {selection[other]:.3f} days for {MODEL_LABELS[other]}). "
            f"On the separate 2025 synthetic holdout, MAE was {final['mae_days']:.3f} and "
            f"{alternative['mae_days']:.3f} days respectively. {METRIC_GLOSSARY['MAE']} "
            f"{DURATION_METHOD[active]} {DURATION_METHOD[other]} "
            "Random forest is available for duration exploration when its separate reviewed artifact can load. "
            f"{DELAY_MODEL} is the separate service-deadline risk model."
        )
    if focus in ("interval", "metrics"):
        if exploration and exploration.forest_report:
            duration = exploration.forest_report
        name = MODEL_LABELS[exploration.model] if exploration else MODEL_LABELS[report["duration_model"]]
        holdout = duration["holdout"]
        coverage = (f"{name} covered {holdout['interval_holdout_coverage']:.1%} of the 2025 synthetic holdout "
                    f"and {duration['stress']['interval_holdout_coverage']:.1%} under the shifted synthetic stress test.")
        if focus == "interval":
            return f"{INTERVAL} {coverage}"
        return (
            f"{name} scored {holdout['mae_days']:.3f} days MAE and {holdout['rmse_days']:.3f} days RMSE on the "
            f"2025 synthetic holdout. The training-median baseline scored {holdout['baseline_mae_days']:.3f} "
            f"days MAE. {coverage} " + " ".join(METRIC_GLOSSARY.values())
        )
    return (f"{RISK} The 2025 synthetic holdout Brier score was {delay['holdout']['brier']:.3f} "
            f"against {delay['holdout']['baseline_brier']:.3f} for a constant late-rate baseline. "
            f"The stress score was {delay['stress']['brier']:.3f}. "
            "Brier is the mean squared probability error. Lower is better.")


def explain_workflow(focus, shipment, result, report, exploration=None, comparison=None):
    exploration = exploration or explore_duration(shipment, result)
    paragraphs = [evaluation_text(focus, report, exploration)]
    if focus == "models" and comparison:
        gap = difference_text(*comparison)
        if gap:
            paragraphs.append(f"{gap} {ATTRIBUTION}")
    if focus == "workflow":
        paragraphs.append(f"{DURATION} {INPUTS} {RISK} {ATTRIBUTION}")
    if exploration:
        option, case = exploration.option, exploration.case
        low, high = case["interval"]
        name = MODEL_LABELS[exploration.model]
        paragraphs.insert(0, f"{service_name(*option_key(option))} · {case['weather']}. "
                          f"{name} estimated {case['days']:.2f} days, with a nominal "
                          f"{low:.2f}–{high:.2f} day interval. {DELAY_MODEL} separately estimates "
                          f"{case['delay_risk']:.1%} modeled service-deadline risk.")
        if exploration.forest_unavailable:
            paragraphs.insert(0, FOREST_FALLBACK)
        if exploration.model == "random_forest":
            paragraphs.insert(1, "This forest estimate is exploratory. Shipping decision uses the Ridge result.")
        if focus in ("inputs", "workflow"):
            paragraphs.append(DURATION_METHOD[exploration.model])
            dimensions = " × ".join(f"{shipment[key]:g}" for key in ("length", "width", "height"))
            paragraphs.append(f"This run used {result['origin']} to {result['destination']}, "
                              f"{shipment['weight']:g} lb, {dimensions} in, and the historical calendar proxy "
                              f"{option['proxy_date']} for shipping on {shipment['shipping_date']}.")
        if focus in ("risk", "interval", "workflow"):
            window = arrival_window(shipment["shipping_date"], case["interval"])
            arrival = "Exploratory arrival window" if exploration.model == "random_forest" else "Arrival window"
            note = f" {arrival} {window[0]} to {window[1]}."
            if shipment.get("deliver_by"):
                note += f" Requested {shipment['deliver_by']}: {deadline_note({'window': window}, shipment)}."
            paragraphs.append(f"The service’s simulated deadline maps to {option['deadline']}.{note}")
    else:
        paragraphs.insert(0, "No current prediction is available. Choose Analyze My Shipment in Shipment Planner "
                          "to use the reviewed model on a supported shipment.")
    return "\n\n".join([*paragraphs, SYNTHETIC_NOTICE])


def explanation_context(focus, report, exploration):
    """Bounded inputs for optional online organization, excluding user text and parcel identifiers."""
    facts = {"focus": focus, "evaluation": "synthetic", "delay_model": DELAY_MODEL,
             "nominal_interval_coverage": NOMINAL_COVERAGE}
    if exploration:
        facts["duration_model"] = MODEL_LABELS[exploration.model]
        option, case = exploration.option, exploration.case
        facts["selected_scenario"] = {
            "service": service_name(*option_key(option)), "weather": case["weather"],
            "modeled_days": round(case["days"], 1),
            "interval_days": [round(bound, 1) for bound in case["interval"]],
            "modeled_service_deadline_risk": round(case["delay_risk"], 3),
        }
    elif report:
        facts["duration_model"] = MODEL_LABELS[report["duration_model"]]
    return facts
