"""Shared project notes for the self-directed chapters and technical reference."""
import streamlit as st

from src.education.deadline import METHOD
from src.education.prediction_workflow import (
    ATTRIBUTION, DURATION, DURATION_METHOD, EXCLUDED_INPUTS, FIXED_SETTINGS, INPUTS, INTERVAL,
    PUBLIC_INPUTS, RISK, TRAINING, reviewed_report,
)
from src.us_simulation.simulator import LOCATIONS

SOURCE = "https://github.com/sixteenamd/RouteWise-AI/blob/main/"
PROJECT_NOTES = {
    1: DURATION,
    2: PUBLIC_INPUTS,
    3: "Intake checks identifiers, covered geography and services, parcel fields and timestamp order. "
       "Only deliveries observed by the cohort cutoff supply training or scoring labels.",
    5: f"{INPUTS} {EXCLUDED_INPUTS}",
    6: TRAINING,
    7: f"{DURATION_METHOD['ridge']} {DURATION_METHOD['random_forest']} "
       "Ridge had lower 2024 selection MAE. The forest is exploratory. Classroom fits stay in this session.",
    8: RISK,
    10: f"{INTERVAL} {METHOD}",
    11: FIXED_SETTINGS,
    14: ATTRIBUTION,
    15: "Monitor routes, services, parcel mix and subgroup errors. Set review thresholds and recalibrate "
        "or withdraw a model when warranted. Shipment entry runs frozen estimators.",
}


def methodology():
    st.subheader("Technical methodology and sources")
    st.write("The dashboard uses the public-profile bundle. Its training labels are synthetic. "
             "Independent evaluation on permissioned deliveries is still needed for operational use.")
    report = reviewed_report()
    if report is None:
        st.info("The reviewed evaluation report is unavailable. Cohort counts are hidden.")
    with st.expander("Inputs, assumptions and coverage", expanded=True):
        st.write(PROJECT_NOTES[5])
        st.write(PUBLIC_INPUTS)
        st.caption(f"Supported states · {', '.join(LOCATIONS)}. Parcels weigh 4–320 oz with sides of 4–24 inches. "
                   "Service-specific 2025 calendar proxies map elapsed days back to the requested shipping date.")
    with st.expander("Training, preprocessing and model selection"):
        st.write(TRAINING)
        if report:
            intake = report["intake"]
            counts = intake["status_counts"]
            rows = report["objectives"]["duration"]["rows"]
            st.write(f"{intake['input_rows']:,} generated scenarios · {counts['delivered']:,} delivered, "
                     f"{counts['undelivered']:,} undelivered and {counts['censored']:,} censored. "
                     f"The duration evaluation used {rows['fit']:,} fit, {rows['calibration']:,} calibration "
                     f"and {rows['holdout']:,} holdout deliveries.")
        st.write(PROJECT_NOTES[3])
        st.write("Validated training rows determine category indicators, numeric medians, missingness indicators "
                 "and scaling. Each later cohort reuses the fitted transformations.")
        st.write(FIXED_SETTINGS)
        st.write(PROJECT_NOTES[7])
    with st.expander("Intervals, deadlines and limitations"):
        st.write(INTERVAL)
        st.write(RISK)
        st.write(METHOD)
        st.caption(f"{ATTRIBUTION} {PROJECT_NOTES[15]}")
    with st.expander("Reproduction and evidence"):
        for label, path in (
            ("Lab reproduction and academic sample", "MACHINE_LEARNING_LAB.md"),
            ("Public reference sources", "PUBLIC_SHIPPING_DATA.md"),
            ("Delivery windows and customer deadlines", "DELIVERY_DEADLINES.md"),
            ("Estimator settings and artifact verification", "PREDICTION_WORKFLOW.md"),
            ("Active public-profile report", "models/us_simulation_public/results.json"),
            ("Exploratory forest report", "models/us_simulation_public_forest/results.json"),
            ("Earlier simulation study", "US_SIMULATION.md"),
            ("Historical routing methodology", "ROUTING_PROTOCOL.md"),
            ("Historical USPS sources", "US_SHIPPING_INTERFACE.md"),
            ("Expanded evaluation and experimental refit", "HYBRID_SHIPPING_DATA.md"),
            ("Price evidence and audit", "PRECISION_PRICING.md"),
        ):
            st.markdown(f"[{label}]({SOURCE}{path})")
