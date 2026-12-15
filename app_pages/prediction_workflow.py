"""Current-shipment comparison and modeling lessons in the existing Model Lab."""

import streamlit as st

from app_pages.modeling_lessons import render_lessons
from src.education.deadline import arrival_window, deadline_note
from src.education.prediction import SYNTHETIC_NOTICE, option_key, service_name
from src.education.prediction_workflow import (
    ATTRIBUTION, DELAY_MODEL, DURATION, DURATION_MODEL_KEY, FOREST_FALLBACK, INTERVAL, METRIC_GLOSSARY, MODEL_LABELS,
    NOMINAL_COVERAGE, RISK, WORKFLOW_TAB, difference_text, duration_comparison, duration_rows, reviewed_forest_report,
    reviewed_report,
)
from src.state import get_saved_shipment

DOCS = "https://github.com/sixteenamd/RouteWise-AI/blob/main/PREDICTION_WORKFLOW.md"
MODEL_PICKER_KEY = "rw_exploration_duration_picker"


def remember_model():
    st.session_state[DURATION_MODEL_KEY] = st.session_state[MODEL_PICKER_KEY]


def render_comparison(report):
    st.subheader("Compare delivery-time predictions")
    active = report["duration_model"]
    choices = [key for key, _ in duration_rows(report)]
    previous = st.session_state.get(DURATION_MODEL_KEY, active)
    chosen = st.selectbox("Delivery-time model to explore", choices,
                          index=choices.index(previous) if previous in choices else 0,
                          key=MODEL_PICKER_KEY, format_func=MODEL_LABELS.get, on_change=remember_model)
    shipment = get_saved_shipment()
    ridge, forest = duration_comparison(shipment, st.session_state.get("education_result"))
    selected, peer = (forest, ridge) if chosen == "random_forest" else (ridge, forest)
    with st.container(border=True, key="rw_panel_selected_duration"):
        if selected is None:
            st.info("No current reviewed prediction is available. Analyze a supported shipment in Shipment Planner "
                    "to compare the available models on its selected service and weather scenario.")
            st.page_link("app_pages/shipment_input.py", label="Open Shipment Planner")
            return None
        if selected.forest_unavailable:
            st.warning(FOREST_FALLBACK)
        elif forest.forest_unavailable:
            st.warning("The random forest prediction is unavailable. The Ridge estimate is available below.")

        forest_selected = selected.model == "random_forest"
        label = "Exploratory current shipment" if forest_selected else "Current shipment"
        option, case = selected.option, selected.case
        low, high = case["interval"]
        window = arrival_window(shipment["shipping_date"], case["interval"])
        gap = difference_text(ridge, forest)
        primary, alternate = st.columns(2) if gap else (st.container(), None)
        with primary:
            st.write(f"**{MODEL_LABELS[selected.model]} · {label}**")
            st.write(f"{service_name(*option_key(option))} · {case['weather']} · "
                     f"**{case['days']:.2f} modeled days** · **{low:.2f}–{high:.2f} days** nominal interval")
        if alternate:
            with alternate:
                peer_low, peer_high = peer.case["interval"]
                label = "Exploratory duration" if peer.model == "random_forest" else "Dashboard duration"
                st.write(f"**{MODEL_LABELS[peer.model]} · {label}**")
                st.write(f"**{peer.case['days']:.2f} modeled days** · "
                         f"**{peer_low:.2f}–{peer_high:.2f} days** nominal interval")
            st.caption(gap)
        st.caption(f"Intervals target {NOMINAL_COVERAGE:.0%} nominal coverage on synthetic data. "
                   f"Selected model arrival window {window[0]} to {window[1]}.")
        if shipment.get("deliver_by"):
            st.caption(f"Requested {shipment['deliver_by']} · {deadline_note({'window': window}, shipment)}")
        st.caption(f"Separate risk model · {DELAY_MODEL} · {case['delay_risk']:.1%} modeled service-deadline miss risk. "
                   f"The service deadline maps to {option['deadline']}. This risk does not apply to your Deliver by date.")
        st.caption("The explorer uses the service and weather from Shipping decision. Ridge supplies the delivery "
                   "duration for carrier rankings, recommendations, and saved decisions.")
    return forest.forest_report


def render_evaluation(report, forest_report):
    with st.expander("Synthetic evaluation and metric glossary"):
        scores = report["selection_mae_days"]
        ridge = report["objectives"]["duration"]
        for column, (key, holdout) in zip(st.columns(2), duration_rows(report)):
            name = MODEL_LABELS[key]
            with column.container(border=True, key=f"rw_panel_duration_{key}"):
                st.write(f"**{name}**")
                st.write(f"2024 selection MAE · **{scores[key]:.3f} days**")
                st.write(f"2025 holdout MAE · **{holdout['mae_days']:.3f} days**")
                st.write(f"2025 holdout RMSE · **{holdout['rmse_days']:.3f} days**")
                duration = ridge if key == report["duration_model"] else forest_report
                if duration:
                    normal = duration["holdout"]["interval_holdout_coverage"]
                    stress = duration["stress"]["interval_holdout_coverage"]
                    st.write(f"{name} interval coverage · **{normal:.1%}** holdout · **{stress:.1%}** stress")
                else:
                    st.caption("Random forest interval coverage is unavailable without its verified evaluation report.")
        holdout = ridge["holdout"]
        st.caption(f"Ridge was selected using 2024 MAE. The training-median baseline scored "
                   f"{holdout['baseline_mae_days']:.3f} days MAE and {holdout['baseline_rmse_days']:.3f} days RMSE "
                   "on the 2025 synthetic holdout.")
        for metric, definition in METRIC_GLOSSARY.items():
            st.write(f"**{metric}** · {definition}")
        st.caption(INTERVAL)
        st.caption(RISK)


def render():
    st.subheader(WORKFLOW_TAB)
    st.caption(SYNTHETIC_NOTICE)
    st.write(DURATION)
    comparison, lessons = st.tabs(["Compare predictions", "Learn the workflow"])
    report = reviewed_report()
    with comparison:
        if report is None:
            st.info("The reviewed evaluation report is unavailable. Model scores and current-shipment model "
                    "exploration cannot be displayed.")
        else:
            forest_report = render_comparison(report)
            render_evaluation(report, forest_report or reviewed_forest_report())
        st.caption(ATTRIBUTION)
        st.page_link("app_pages/recommendations.py", label="Ask RouteWise how a prediction was produced")
    with lessons:
        st.page_link("app_pages/machine_learning_lab.py", label="Try the Machine Learning Lab experiments")
        render_lessons(report)
    st.markdown(f"[Prediction workflow, data sources and reproduction]({DOCS})")
