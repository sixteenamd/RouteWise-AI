"""Read-only comparison for the current shipment."""

import streamlit as st

from app_pages.education_prediction import scenario_table
from app_pages.lab.research import duration_scores
from src.education.deadline import arrival_window, deadline_note
from src.education.prediction import SYNTHETIC_NOTICE, option_key, service_name
from src.education.prediction_workflow import (
    ATTRIBUTION, DELAY_MODEL, DURATION, DURATION_MODEL_KEY, FOREST_FALLBACK, MODEL_LABELS,
    NOMINAL_COVERAGE, WORKFLOW_TAB, difference_text, duration_comparison, duration_rows, reviewed_forest_report,
    reviewed_report,
)
from src.state import get_saved_shipment
from src.us_simulation.simulator import distance_miles

DOCS = "https://github.com/sixteenamd/RouteWise-AI/blob/main/PREDICTION_WORKFLOW.md"
MODEL_PICKER_KEY = "rw_exploration_duration_picker"


def remember_model():
    st.session_state[DURATION_MODEL_KEY] = st.session_state[MODEL_PICKER_KEY]


def render_comparison(report):
    active = report["duration_model"]
    choices = [key for key, _ in duration_rows(report)]
    previous = st.session_state.get(DURATION_MODEL_KEY, active)
    chosen = st.selectbox("Delivery-time model to explore", choices,
                          index=choices.index(previous) if previous in choices else 0,
                          key=MODEL_PICKER_KEY, format_func=MODEL_LABELS.get, on_change=remember_model)
    shipment = get_saved_shipment()
    result = st.session_state.get("education_result")
    ridge, forest = duration_comparison(shipment, result)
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
            st.caption(f"Arrival window {window[0]} to {window[1]}")
        if alternate:
            with alternate:
                peer_low, peer_high = peer.case["interval"]
                label = "Exploratory duration" if peer.model == "random_forest" else "Dashboard duration"
                st.write(f"**{MODEL_LABELS[peer.model]} · {label}**")
                st.write(f"**{peer.case['days']:.2f} modeled days** · "
                         f"**{peer_low:.2f}–{peer_high:.2f} days** nominal interval")
                start, end = arrival_window(shipment["shipping_date"], peer.case["interval"])
                st.caption(f"Arrival window {start} to {end}")
            st.caption(gap)
        st.caption(f"Intervals target {NOMINAL_COVERAGE:.0%} nominal coverage on synthetic data.")
        if shipment.get("deliver_by"):
            st.caption(f"Selected model · requested {shipment['deliver_by']} · {deadline_note({'window': window}, shipment)}")
        st.caption(f"Separate risk model · {DELAY_MODEL} · {case['delay_risk']:.1%} modeled service-deadline miss risk. "
                   f"The service deadline maps to {option['deadline']}. This risk does not apply to your Deliver by date.")
        st.caption("The explorer uses the service and weather from Shipping decision. Ridge supplies the delivery "
                   "duration for carrier rankings, recommendations, and saved decisions.")
    with st.expander("Scenario details and service calendars"):
        st.caption(f"Dashboard Ridge and logistic regression · {service_name(*option_key(option))} · changes from Clear")
        miles = distance_miles(result["origin"], result["destination"])
        st.caption(f"{result['origin']} to {result['destination']} · {miles:,.0f} miles of state reference "
                   "distance. The models do not use the estimated carrier route length.")
        st.dataframe(scenario_table(option).round(2), hide_index=True)
        st.dataframe([{"Service": service_name(*option_key(item)), "Historical simulation proxy": item["proxy_date"]}
                      for item in result["options"]], hide_index=True)
    if st.button("Return to Delivery Dashboard"):
        st.session_state["education_open"] = True
        st.switch_page("app_pages/ml_predictions.py")
    return forest.forest_report


def render():
    st.subheader(WORKFLOW_TAB)
    st.caption(SYNTHETIC_NOTICE)
    st.write(DURATION)
    report = reviewed_report()
    if report is None:
        st.info("The reviewed evaluation report is unavailable. Model scores and current-shipment model "
                "exploration cannot be displayed.")
    else:
        forest_report = render_comparison(report)
        duration_scores(report, forest_report or reviewed_forest_report())
    st.caption(ATTRIBUTION)
    st.page_link("app_pages/recommendations.py", label="Ask RouteWise how a prediction was produced")
    st.markdown(f"[Prediction workflow, data sources and reproduction]({DOCS})")
