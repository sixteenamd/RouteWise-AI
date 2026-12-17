"""Standalone case study. No writes to planner, dashboard, assistant memory or history."""
from datetime import timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
from skops.io.exceptions import UntrustedTypesFoundException

from app_pages.lab import case_methods, case_metrics
from app_pages.lab.case_visuals import architecture, cards, window
from app_pages.lab.methodology import SOURCE
from src.carrier_quotes import shipment_identity
from src.education.assistant_tools import collect, topic_for
from src.education.deadline import METHOD, deadline_note
from src.education.prediction import (
    DASHBOARD_WEATHER, SYNTHETIC_NOTICE, option_key, price_matches, rank_options, service_name,
)
from src.education.prediction_workflow import reviewed_forest_report
from src.education.pricing import option_estimate, price_label
from src.ml_lab.case_study import DEFAULT, SERVICES, example, inspect_fit, trace
from src.state import get_saved_quotes, get_saved_shipment
from src.us_simulation.lab import load_public_simulation
from src.us_simulation.simulator import LOCATIONS
from src.validation import SHIPPING_PRIORITIES

TITLE = "How RouteWise AI Predicts"
VIEWS = ["Walkthrough", "System map", "Data & training", "Models", "Metrics guide", "What if?", "Decisions"]
MEASURES = {"weight": "Weight (lb)", "length": "Length (in)", "width": "Width (in)", "height": "Height (in)"}
PROMPTS = [
    "Walk me through how RouteWise made this prediction.",
    "Why is Ridge Regression used?",
    "What does this delivery risk percentage mean?",
    "Which features influenced the modeled result?",
    "How reliable is this prediction?",
    "What would happen if severe weather affected this shipment?",
    "How could RouteWise improve its predictive accuracy?",
]


def inputs():
    saved = get_saved_shipment()
    use_saved = saved and st.toggle("Use a copy of my saved shipment", key="case_saved")
    source = saved if use_saved else example()
    state = st.session_state
    snapshot = state.get("education_result") or {}
    if not use_saved or snapshot.get("shipment") != saved:
        snapshot = {}
    selected = snapshot.get("selected")
    initial = service_name(*selected) if selected else DEFAULT
    defaults = source | dict(service=initial, weather=snapshot.get("weather", "Clear"),
                             deliver_by=source.get("deliver_by"))
    reset = state.get("case_seed") != (bool(use_saved), defaults)
    state.case_seed = (bool(use_saved), defaults)
    label = "Saved copy" if use_saved else "Example shipment"
    with st.expander(f"{label} · edit parcel, service, dates and weather"):
        reset = st.button("Restore starting values", key="case_reset") or reset
        for key, value in defaults.items():
            if reset or "case_" + key not in state:
                state["case_" + key] = float(value) if key in MEASURES else value
        st.caption("12 supported states · " + ", ".join(LOCATIONS) + " · 0.25–20 lb · 4–24 inches per side")
        a, b = st.columns(2)
        parcel = dict(mode=source["mode"], origin_zip=a.text_input("Origin ZIP", key="case_origin_zip"),
                      destination_zip=b.text_input("Destination ZIP", key="case_destination_zip"))
        for (key, name), cell in zip(MEASURES.items(), st.columns(4)):
            parcel[key] = cell.number_input(name, key="case_" + key, value=None, step=0.25)
        a, b = st.columns(2)
        parcel["shipping_date"] = a.date_input("Shipping date", key="case_shipping_date", value=None)
        parcel["deliver_by"] = b.date_input("Deliver by (optional)", key="case_deliver_by", value=None)
        service = a.selectbox("Carrier and service", list(SERVICES), key="case_service")
        weather = b.selectbox("Synthetic weather", DASHBOARD_WEATHER, key="case_weather")
        parcel["priority"] = st.radio("Shipping priority", SHIPPING_PRIORITIES, horizontal=True, key="case_priority")
        st.caption("Change a field to recalculate. Nothing here edits the dashboard or saves a shipping decision.")
    quotes = get_saved_quotes() if use_saved and shipment_identity(parcel) == shipment_identity(saved) else ()
    return parcel, service, weather, quotes, state.get("education_zip_confirmations", {}) if use_saved else {}


def walkthrough(run, fit, report, forest):
    p, f = run.shipment, fit["features"]
    low, high = run.case["interval"]
    st.subheader("Follow a RouteWise Prediction")
    cards(("Ridge duration", f"{run.case['days']:.2f} days", "From simulated handoff"),
          ("Service miss risk", f"{run.case['delay_risk']:.1%}", "Calibrated logistic model"),
          ("Service target", run.selected["deadline"], "Modeled service date"),
          (p["priority"] + " · clear", run.leader, "Comparison across services"))
    st.caption("Risk concerns the simulated service promise, never your requested date. The ranking uses "
               "clear conditions even when you inspect a disruption. " + run.reason)
    window(run)
    st.markdown("#### Trace the calculation")
    st.caption("Open any stage to see the numbers behind this parcel.")
    steps = [
        ("Shipment", f"{p['weight']:g} lb · {p['length']:g} × {p['width']:g} × {p['height']:g} in",
         f"Ship {p['shipping_date']} from {p['origin_zip']} to {p['destination_zip']}. "
         f"Requested date · {p.get('deliver_by') or 'none'}. The selected service is the one being inspected."),
        ("Validate and convert", f"{p['weight']:g} × 16 = {f['weight_oz']:g} oz",
         "The planner checks ZIP format, positive measurements, priority and date order. The public model "
         "also requires covered states, 4–320 oz and 4–24 inches per side. Dimensions remain in inches."),
        ("Construct features", f"{f['distance_miles']:,.1f} proxy miles · {run.weather}",
         f"State reference points approximate distance, with 60 miles within a state. The nearest supported "
         f"2025 proxy date is {run.selected['proxy_date']}. Simulated acceptance is at 16:00 UTC. "
         f"Planned time is {f['planned_calendar_days']:.3f} days. Risk also receives {f['promise_hours']:.0f} hours. "
         f"Holiday pressure is {f['holiday_pressure']}. Synthetic weather is a scenario, never a live forecast."),
        ("Encode and scale", f"{len(fit['terms'])} Ridge columns",
         "One-hot columns represent the service, carrier, states, month and weekday. The training-only "
         "numeric pipeline fills gaps and subtracts each mean before dividing by its learned scale."),
        ("Predict elapsed days", f"{fit['intercept']:.3f} + ({fit['terms'].Days.sum():.3f}) = {fit['raw_days']:.3f}",
         "Ridge adds the fitted intercept and weighted inputs, then floors the result at zero. "
         "Open Models → Ridge to audit every term. Displayed values are rounded."),
        ("Calibrate risk", f"{fit['raw_probability']:.2%} → {run.case['delay_risk']:.2%}",
         f"The classifier score {fit['score']:.4f} passes through a second sigmoid fitted in 2023. "
         "The resulting probability concerns missing the simulated service target, conditional on delivery."),
        ("Build a nominal 90% interval", f"{low:.2f}–{high:.2f} days",
         f"Sort absolute errors on the {report['objectives']['duration']['rows']['calibration']:,} calibration deliveries. "
         f"Take rank ceil((n + 1) × 0.90), counting from one. Add and subtract the resulting {fit['margin']:.3f} "
         "days and floor the lower bound at zero. Coverage describes many shipments."),
        ("Project onto the calendar", " → ".join(run.window),
         f"Add the lower bound rounded down and upper bound rounded up to {p['shipping_date']}. "
         "These elapsed calendar days already reflect simulated service-calendar assumptions."),
        ("Check Deliver by", run.deadline[0] if p.get("deliver_by") else "No requested date", METHOD),
        ("Compare six services", run.leader, run.reason + " See Decisions to compare priorities and price evidence."),
    ]
    for n, (name, value, explanation) in enumerate(steps, 1):
        with st.expander(f"{n:02} · {name} — {value}"):
            st.write(explanation)
            if n == 3:
                st.json(f)
            if n == 4:
                st.dataframe(fit["stats"], hide_index=True)
            if n == 7:
                case_metrics.coverage(report, forest)
            if n == 10:
                service_table(run)


def service_table(run):
    prices = price_matches(run.options, run.quotes, run.shipment)
    rows = []
    for opt in run.options:
        key = option_key(opt)
        estimate = option_estimate(opt)
        slot = run.ranked.index(opt) + 1 if opt in run.ranked else None
        rows.append({"Service": service_name(*key), "Rank": slot, "Days": round(opt["normal"]["days"], 2),
                     "Service risk": f"{opt['normal']['delay_risk']:.1%}", "Arrival": " → ".join(opt["window"]),
                     "Requested date": deadline_note(opt, run.shipment) or "Unset",
                     "Eligible entered": f"${prices[key][1]:.2f}" if key in prices else "—",
                     "Educational": price_label(estimate), "Basis": estimate["kind"] if estimate else "Unavailable"})
    st.dataframe(pd.DataFrame(rows), hide_index=True)
    st.caption("Clear-weather ranking. A blank rank means the service is outside this comparison. "
               "Entered totals are user supplied. Educational ranges cannot establish a live quote or a guarantee.")


def decisions(run):
    st.subheader("From prediction to shipping decision")
    st.write("The engine compares all six clear-weather services. Inspecting one service or changing "
             "its weather scenario does not restrict the candidates. These are deterministic business rules.")
    service_table(run)
    st.markdown("#### Same shipment, different priorities")
    for priority in SHIPPING_PRIORITIES:
        ranked, why = rank_options(run.options, run.quotes, run.shipment | {"priority": priority}, None)
        name = service_name(*option_key(ranked[0])) if ranked else "No supported choice"
        st.markdown(f"**{priority} · {name}**  \n{why}")
    with st.expander("How the decision rules work", expanded=True):
        st.write("Cheapest and Balanced first require the entire modeled window to fit a requested date. "
                 "Fastest orders by duration, then risk, and reports the deadline assessment even when uncertain. "
                 "No requested date means no deadline filter.")
        st.write("Cheapest cannot combine entered prices with educational ranges. With no entered prices, "
                 "a USPS retail comparison is scoped to that evidence. A lower estimate cannot prove an overall winner.")
        st.markdown(
            "**Balanced on the dashboard** · lower score wins\n"
            "- Complete entered totals on comparable terms → 50% cost, 25% duration, 25% service risk. "
            "Cost and duration are divided by their eligible maxima.\n"
            "- With a requested date, no eligible entered prices and compatible USPS estimates for the entire "
            "feasible set → 50% cost, 30% duration, 20% risk. Price scales across range extremes and duration "
            "across its observed span. Ranking uses central prices and tests sensitivity to overlap.\n"
            "- Otherwise → 50% normalized duration and 50% risk. Missing prices never count as zero.")
    st.markdown("#### What would make this operational?")
    st.write("Outcomes are simulated. Coarse geography, assumed service calendars and weather proxies can "
             "miss local disruptions. Obtain permissioned handoffs, frozen original promises, point-in-time "
             "forecasts and outcomes including unresolved parcels. Improve lane and cutoff features, calibrate "
             "on later records and independently validate by service, geography and season. Monitor error, "
             "coverage, probability calibration and drift. Recheck fees and carrier commitments before booking.")
    st.markdown(f"[Deadline methodology]({SOURCE}DELIVERY_DEADLINES.md) · [Ranking implementation]({SOURCE}src/education/prediction.py)")


def experiment(run, models, confirmations):
    st.subheader("Change one input")
    choices = {"Synthetic weather": "weather", "Deliver by": "deliver_by", "Shipping priority": "priority",
               "Carrier service": "service", "Origin ZIP": "origin_zip", "Destination ZIP": "destination_zip",
               **{name: key for key, name in MEASURES.items()}}
    axis = choices[st.selectbox("What would you like to vary?", list(choices), key="case_axis")]
    parcel = run.shipment.copy()
    service, weather = run.service, run.weather
    if axis == "weather":
        weather = st.selectbox("Alternative weather", [w for w in DASHBOARD_WEATHER[::-1] if w != weather])
    elif axis == "service":
        service = st.selectbox("Alternative service", [s for s in SERVICES if s != service])
    elif axis == "priority":
        parcel[axis] = st.selectbox("Alternative priority", [p for p in SHIPPING_PRIORITIES if p != parcel[axis]])
    elif axis == "deliver_by":
        earlier = (parcel.get(axis) or parcel["shipping_date"] + timedelta(days=5)) - timedelta(days=2)
        parcel[axis] = st.date_input("Alternative deadline", max(parcel["shipping_date"], earlier))
    elif axis in MEASURES:
        parcel[axis] = st.number_input("Alternative " + MEASURES[axis], value=float(parcel[axis]) + 1., step=.25)
    else:
        parcel[axis] = st.text_input("Alternative ZIP", "10001" if parcel[axis] != "10001" else "77002")
    quotes = run.quotes if shipment_identity(parcel) == shipment_identity(run.shipment) else ()
    alt = trace(models, parcel, service, weather, quotes, confirmations)
    window(run)
    window(alt)
    st.caption("Original above · modified below")
    rows = [{"Case": name, "Service": item.service, "Weather": item.weather, "Days": round(item.case["days"], 3),
             "Service risk": f"{item.case['delay_risk']:.2%}", "Deadline": item.deadline[0],
             "Priority": item.shipment["priority"], "Clear ranking leader": item.leader}
            for name, item in (("Original", run), ("Modified", alt))]
    st.dataframe(pd.DataFrame(rows), hide_index=True)
    st.write(f"**Change** · {alt.case['days']-run.case['days']:+.3f} days · "
             f"{100*(alt.case['delay_risk']-run.case['delay_risk']):+.2f} percentage points of service risk.")
    st.write(f"**Modified comparison** · {alt.leader}. {alt.reason}")
    st.caption("Deadline and priority change decision rules only. Weather and service change the inspected "
               "prediction while ranking still compares all clear cases. Parcel changes can affect features "
               "and prices and discard unmatched quotes. This demonstrates model sensitivity, not causation.")


def ask(run, confirmations):
    with st.expander("Ask RouteWise about this example"):
        q = st.selectbox("Try a question locally", PROMPTS, index=None, key="case_ask")
        if q:
            # Only curated prompts enter the offline dispatcher. No account, chat or network handler.
            answer = collect(topic_for(q, None), q, shipment=run.shipment, result=run.dashboard(),
                             quotes=run.quotes, confirmations=confirmations)
            st.text(answer.local_text)
            if answer.facts.get("focus") == "inputs":
                st.caption("See Models → Ridge for signed equation terms. These depend on the encoding "
                           "and cannot establish an individual causal effect.")
        st.caption("This local explanation uses the Lab example. For follow-up questions, Ask RouteWise uses "
                   "its own shipment context and privacy settings. No Lab inputs or prompts are sent automatically.")
        st.page_link("app_pages/recommendations.py", label="Open Ask RouteWise")


def render():
    with st.container(key="rw_panel_lab_case"):
        case_study()


def case_study():
    st.html(Path(__file__).resolve().parents[2] / "assets/case_study.css")
    st.markdown(f'<section class="rw-decision"><div class="rw-scope">Interactive case study · synthetic parcels</div>'
                f'<h2>{TITLE}</h2><p>Which service fits a deadline? Trace delivery time and risk from fitted '
                'models to a rule-based comparison. Try a change without editing your shipment.</p></section>',
                unsafe_allow_html=True)
    view = st.radio("Case study", VIEWS, horizontal=True, label_visibility="collapsed", key="rw_priority_case")
    if view == "System map":
        architecture()
    try:
        models, report = st.cache_resource(load_public_simulation)()
    except (OSError, ValueError, UntrustedTypesFoundException):
        st.warning("The reviewed public model could not be verified. Predictions are unavailable.")
        return
    forest = reviewed_forest_report()
    if view == "Data & training":
        case_methods.data(report, forest)
    # Render the editor on every view to preserve Streamlit widget values between sections.
    parcel, service, weather, quotes, confirmations = inputs()
    try:
        run = trace(models, parcel, service, weather, quotes, confirmations)
        fit = inspect_fit(models, run)
        st.caption(f"{run.origin} → {run.destination} · {service} · {weather} · {SYNTHETIC_NOTICE}")
        if view == "Walkthrough":
            walkthrough(run, fit, report, forest)
        elif view == "Models":
            method = st.radio("Inspect", ["Ridge", "Logistic risk", "Ridge vs forest"], horizontal=True)
            if method == "Ridge":
                case_methods.ridge(fit)
            elif method == "Logistic risk":
                case_methods.risk(run, fit, report)
            else:
                case_methods.compare_models(run, report)
        elif view == "Metrics guide":
            case_metrics.metrics(run, fit, report, forest)
        elif view == "What if?":
            experiment(run, models, confirmations)
        elif view == "Decisions":
            decisions(run)
        ask(run, confirmations)
    except (ValueError, OverflowError) as error:
        st.warning(str(error))
