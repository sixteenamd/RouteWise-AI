from datetime import date

import pandas as pd
import skops.io
import streamlit as st

from app_pages.routing_research import render as render_routing
from app_pages.us_simulation_lab import render as render_simulation
from src.ml.duration_artifact import load_duration_model

STATES = (
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS",
    "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC",
    "SE", "SP", "TO",
)

research = st.radio(
    "Research area",
    ("Historical Olist (Brazil)", "U.S. Last-Mile Routing", "U.S. Delivery Prediction",
     "U.S. Delivery Simulation Lab"),
    horizontal=True,
)
if research == "U.S. Last-Mile Routing":
    render_routing()
    st.stop()

if research == "U.S. Delivery Simulation Lab":
    render_simulation()
    st.stop()

if research == "U.S. Delivery Prediction":
    st.title("U.S. Delivery Prediction")
    st.info("U.S. prediction model not yet available.")
    st.write(
        "The delivery-duration and delay-risk models each need permissioned U.S. parcel records "
        "with carrier, service, origin and destination states, carrier acceptance times, "
        "and actual delivery times. Delay risk also needs the original delivery deadline "
        "and when it was recorded."
    )
    st.write(
        "Archived NOAA forecasts and weather observations available at acceptance could help "
        "explain disruptions. Any benefit would need to be measured on later shipments."
    )
    st.caption(
        "The trained Olist model covers historical Brazilian orders. "
        "The U.S. last-mile model was evaluated on historical route sequencing. "
        "U.S. parcel duration and delay risk still need their own validation."
    )
    st.stop()

st.title("Historical ML Demo")
st.write("Estimate purchase-to-delivery duration for a hypothetical Brazilian marketplace order.")
st.caption(
    "Trained on Olist purchases from 2016–2018 with recorded deliveries. "
    "The estimate includes fulfillment and transit. It does not apply to U.S. shipments, "
    "current carrier services, cancellations, or unresolved deliveries."
)
st.markdown("[Olist data and attribution](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) · CC BY-NC-SA 4.0")
st.info("Delay probabilities remain exploratory and are unavailable in this demo.")

try:
    model, manifest = st.cache_resource(load_duration_model)()
except (OSError, KeyError, ValueError, skops.io.exceptions.UntrustedTypesFoundException):
    st.error("The reviewed duration model could not be loaded.")
    st.stop()

mae = manifest["mae_days"]
baseline = manifest["baseline_mae_days"]
improvement = (baseline - mae) / baseline * 100
accuracy, comparison = st.columns(2)
accuracy.metric("Holdout mean absolute error", f"{mae:.2f} days")
comparison.metric("Lower error vs. median baseline", f"{improvement:.1f}%")
st.caption(
    f"July–August 2018 holdout · {manifest['holdout_orders']:,} orders · "
    f"Baseline MAE {baseline:.2f} days. MAE describes historical average error."
)

with st.form("olist_duration"):
    purchase = st.date_input(
        "Purchase date", date(2018, 7, 16),
        min_value=date(2016, 9, 4), max_value=date(2018, 10, 17),
    )
    origin, destination = st.columns(2)
    seller = origin.selectbox("Seller state (single-seller orders)", STATES, index=25)
    customer = destination.selectbox("Customer state", STATES, index=18)
    item_count = st.number_input("Number of items", min_value=1, value=1)
    seller_count = st.number_input("Number of sellers", min_value=1, value=1)
    missing_weight = st.number_input("Items with unknown weight", min_value=0, value=0)
    weight = st.number_input("Total known item weight (g)", min_value=0.0, value=500.0)
    length = st.number_input(
        "Longest known item (cm)", min_value=0.0, value=20.0, help="Enter 0 if unknown."
    )
    submitted = st.form_submit_button("Predict delivery duration", type="primary")

if submitted:
    st.session_state.pop("olist_duration_explanation", None)
    if seller_count > item_count or missing_weight > item_count:
        st.error("Seller count and unknown-weight item count cannot exceed item count.")
    elif missing_weight < item_count and weight <= 0:
        st.error("Enter a positive total weight for items with known weights.")
    else:
        features = pd.DataFrame([{
            "customer_state": customer,
            "seller_state": seller if seller_count == 1 else "MULTIPLE_OR_UNKNOWN",
            "purchase_month": purchase.month,
            "purchase_weekday": purchase.weekday(),
            "item_count": item_count,
            "seller_count": seller_count,
            "known_weight_g": weight if missing_weight < item_count else float("nan"),
            "missing_weight_count": missing_weight,
            "max_item_length_cm": length or float("nan"),
        }])
        days = max(0.0, float(model.predict(features)[0]))
        st.session_state["olist_duration_explanation"] = {
            "days": round(days, 2),
            "mae_days": round(mae, 2),
            "baseline_mae_days": round(baseline, 2),
        }
        st.metric("Predicted purchase-to-delivery duration", f"{days:.2f} days")
        st.caption("Example prediction for the inputs above. Actual delivery times can vary.")
