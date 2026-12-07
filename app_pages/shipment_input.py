import streamlit as st

from src.state import get_saved_shipment, save_shipment, shipment_form_values, shipment_summary
from src.validation import SHIPPING_MODES, SHIPPING_PRIORITIES, validate_shipment

st.title("Shipment Input")
st.caption("U.S. Shipping Planner · Domestic single-parcel shipping")
st.write("Enter your shipment and priorities to review the details and available carrier information.")

saved = get_saved_shipment()
if saved:
    with st.expander("Copy saved shipment summary"):
        st.code(shipment_summary(saved), language=None)
    st.caption("Changing shipment details clears its saved quotes. Changing only the preference reranks them.")

defaults = shipment_form_values()
with st.form("shipment_input", border=False):
    mode = st.radio(
        "Shipping mode",
        SHIPPING_MODES,
        index=SHIPPING_MODES.index(defaults["mode"]),
        horizontal=True,
    )

    origin, destination = st.columns(2)
    origin_zip = origin.text_input("Origin ZIP code", value=defaults["origin_zip"])
    destination_zip = destination.text_input(
        "Destination ZIP code", value=defaults["destination_zip"]
    )

    st.subheader("Package details")
    weight = st.number_input("Package weight (lb)", value=defaults["weight"])
    length_column, width_column, height_column = st.columns(3)
    length = length_column.number_input("Package length (in)", value=defaults["length"])
    width = width_column.number_input("Package width (in)", value=defaults["width"])
    height = height_column.number_input("Package height (in)", value=defaults["height"])

    date_column, priority_column = st.columns(2)
    shipping_date = date_column.date_input("Shipping date", value=defaults["shipping_date"])
    priority = priority_column.selectbox(
        "Shipping priority",
        SHIPPING_PRIORITIES,
        index=SHIPPING_PRIORITIES.index(defaults["priority"]),
    )

    submitted = st.form_submit_button("Compare Shipping Options", type="primary")

    predict = st.form_submit_button("Predict delivery (synthetic)")

if submitted or predict:
    shipment = {
        "mode": mode,
        "origin_zip": origin_zip,
        "destination_zip": destination_zip,
        "weight": weight,
        "length": length,
        "width": width,
        "height": height,
        "shipping_date": shipping_date,
        "priority": priority,
    }
    errors = validate_shipment(shipment)
    for error in errors:
        st.error(error)
    if not errors:
        save_shipment(shipment)
        if predict:
            st.session_state["education_open"] = True
            st.session_state["education_mode"] = True
            st.switch_page("app_pages/ml_predictions.py")
        st.switch_page("app_pages/carrier_rates.py")
