"""Read-only workflow and reviewed model comparison in the existing Model Lab."""

import streamlit as st

from src.education.deadline import METHOD, arrival_window, deadline_note
from src.education.prediction import SYNTHETIC_NOTICE, option_key, service_name
from src.education.prediction_workflow import (
    ATTRIBUTION, DELAY_MODEL, DURATION, DURATION_MODEL_KEY, EXCLUDED_INPUTS, FOREST_FALLBACK, INPUTS, INTERVAL,
    MODEL_LABELS, PUBLIC_INPUTS, RISK, TRAINING, duration_rows, explore_duration, reviewed_report,
)
from src.state import get_saved_shipment
from src.us_simulation.simulator import LOCATIONS

DOCS = "https://github.com/sixteenamd/RouteWise-AI/blob/main/PREDICTION_WORKFLOW.md"
MODEL_PICKER_KEY = "rw_exploration_duration_picker"


def remember_model():
    st.session_state[DURATION_MODEL_KEY] = st.session_state[MODEL_PICKER_KEY]


def render_comparison(report):
    st.subheader("Compare delivery-time models")
    active = report["duration_model"]
    scores = report["selection_mae_days"]
    rows = duration_rows(report)
    for column, (key, holdout) in zip(st.columns(2), rows):
        with column.container(border=True, key=f"rw_panel_duration_{key}"):
            st.write(f"**{MODEL_LABELS[key]}**")
            st.caption("Active dashboard model" if key == active else "Exploratory duration model")
            st.write(f"2024 selection MAE · **{scores[key]:.3f} days**")
            st.write(f"2025 holdout MAE · **{holdout['mae_days']:.3f} days**")
            st.write(f"2025 holdout RMSE · **{holdout['rmse_days']:.3f} days**")
    _, holdout = rows[0]
    st.caption(f"{MODEL_LABELS[active]} had the lowest 2024 selection MAE. Both models were then scored on the "
               f"same 2025 synthetic holdout. The training-median baseline scored {holdout['baseline_mae_days']:.3f} "
               f"days MAE and {holdout['baseline_rmse_days']:.3f} days RMSE.")
    st.caption("MAE is average absolute error. RMSE gives larger misses more weight. Both are measured in days, "
               "and lower is better.")

    choices = [key for key, _ in rows]
    previous = st.session_state.get(DURATION_MODEL_KEY, active)
    chosen = st.selectbox("Delivery-time model to explore", choices,
                          index=choices.index(previous) if previous in choices else 0,
                          key=MODEL_PICKER_KEY, format_func=MODEL_LABELS.get, on_change=remember_model)
    shipment = get_saved_shipment()
    result = st.session_state.get("education_result")
    exploration = explore_duration(shipment, result, chosen)
    with st.container(border=True, key="rw_panel_selected_duration"):
        if exploration is None:
            st.write(f"**{MODEL_LABELS[chosen]} · Current shipment**")
            st.info("No current reviewed prediction is available. Analyze a supported shipment in Shipment Planner "
                    "to see its selected dashboard result here.")
            st.page_link("app_pages/shipment_input.py", label="Open Shipment Planner")
            return None
        if exploration.forest_unavailable:
            st.warning(FOREST_FALLBACK)
        forest = exploration.model == "random_forest"
        label = "Exploratory current shipment" if forest else "Current shipment"
        st.write(f"**{MODEL_LABELS[exploration.model]} · {label}**")
        option, case = exploration.option, exploration.case
        low, high = case["interval"]
        window = arrival_window(shipment["shipping_date"], case["interval"])
        st.write(f"{service_name(*option_key(option))} · {case['weather']} · "
                 f"**{case['days']:.1f} modeled days** · **{low:.1f}–{high:.1f} days** nominal interval")
        st.caption(f"Illustrative arrival {window[0]} to {window[1]} · Simulated service deadline {option['deadline']}")
        if shipment.get("deliver_by"):
            st.caption(f"Requested {shipment['deliver_by']} · {deadline_note({'window': window}, shipment)}")
        st.caption(f"Separate risk model · {DELAY_MODEL} · {case['delay_risk']:.1%} modeled service-deadline miss risk.")
        if forest:
            st.caption("This estimate is for exploration. Rankings, recommendations and saved decisions use Ridge.")
        st.caption("This view reads the selected service and weather scenario from Shipping decision.")
    return exploration


def render_risk(report, exploration):
    st.subheader("Understand the interval and delay risk")
    st.write(INTERVAL)
    st.write(RISK)
    duration, delay = (report["objectives"][key] for key in ("duration", "delay"))
    if exploration and exploration.forest_report:
        duration = exploration.forest_report
    name = MODEL_LABELS[exploration.model] if exploration else MODEL_LABELS[report["duration_model"]]
    for column, label, key in zip(st.columns(2), ("2025 synthetic holdout", "Shifted synthetic stress test"),
                                  ("holdout", "stress")):
        with column.container(border=True, key=f"rw_panel_workflow_{key}"):
            st.write(f"**{label}**")
            st.write(f"{name} interval coverage · **{duration[key]['interval_holdout_coverage']:.1%}**")
            st.write(f"Delay Brier score · **{delay[key]['brier']:.3f}** "
                     f"(baseline {delay[key]['baseline_brier']:.3f})")
            st.write(f"Delay average precision · **{delay[key]['average_precision']:.3f}**")
    st.caption("Coverage is the share of synthetic outcomes inside their intervals. Brier is mean squared "
               "probability error, so lower is better. Average precision summarizes how well scores rank late cases, "
               "so higher is better. Its value also depends on how common late cases are.")
    st.caption("The stress generator increased weather penalties, handling times, and disruptions. "
               "Interval coverage fell and the delay Brier score was worse than the constant late-rate baseline. "
               "These results describe the simulator and do not establish performance on real parcels.")
    st.write(METHOD)


def render():
    st.subheader("Prediction Workflow")
    st.caption(SYNTHETIC_NOTICE)
    st.write(DURATION)
    with st.expander("Shipment inputs and data preparation"):
        st.write(INPUTS)
        st.write(PUBLIC_INPUTS)
        st.write(EXCLUDED_INPUTS)
        st.write(f"Covered states are {', '.join(LOCATIONS)}. The simulator supports 4–320 oz and "
                 "4–24 inches per side. The dashboard maps each entered shipping date to a "
                 "nearby supported 2025 service date so the simulation can use its historical calendar. "
                 "The resulting interval is displayed from your entered shipping date.")
        st.write(TRAINING)
        st.write("Before fitting, the pipeline turns categories into indicator columns, fills missing numbers "
                 "with training medians and scales numeric inputs. Later cohorts reuse that preprocessing.")
        st.caption(ATTRIBUTION)

    report = reviewed_report()
    if report is None:
        st.info("The reviewed evaluation report is unavailable. Model scores and current-shipment model "
                "exploration cannot be displayed.")
    else:
        rows = report["objectives"]["duration"]["rows"]
        st.caption(f"{report['intake']['input_rows']:,} synthetic parcels generated. "
                   f"Of those, {rows['fit']:,} eligible deliveries were used to fit the models, "
                   f"{rows['calibration']:,} to calibrate them, and {rows['holdout']:,} to evaluate them on "
                   "the final holdout. A separate 2024 cohort was used to choose the duration model.")
        render_risk(report, render_comparison(report))
    st.page_link("app_pages/recommendations.py", label="Ask RouteWise how a prediction was produced")
    st.markdown(f"[Prediction workflow, data sources and reproduction]({DOCS})")
