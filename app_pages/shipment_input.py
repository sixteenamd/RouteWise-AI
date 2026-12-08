import streamlit as st

from src.state import get_saved_shipment, save_shipment, shipment_form_values, shipment_summary
from src.validation import SHIPPING_MODES, SHIPPING_PRIORITIES, validate_shipment

st.title("Shipment Planner")
st.write("Compare modeled delivery times, published retail estimates, and weather for a U.S. parcel.")

saved = get_saved_shipment()
if saved:
    with st.expander("Copy saved shipment summary"):
        st.code(shipment_summary(saved), language=None)
    st.caption("Changing shipment details clears its saved quotes. Changing only the preference or delivery deadline keeps your quotes.")

defaults = shipment_form_values()
with st.form("shipment_input"):
    mode = st.radio(
        "Shipping mode",
        SHIPPING_MODES,
        index=SHIPPING_MODES.index(defaults["mode"]),
        horizontal=True,
    )

    st.subheader("Where is it going?")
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

    date_column, deadline_column, priority_column = st.columns(3)
    shipping_date = date_column.date_input("Shipping date", value=defaults["shipping_date"])
    deliver_by = deadline_column.date_input(
        "Deliver by", value=defaults.get("deliver_by"),
        help="Optional. Delivery by the end of this date at the destination.",
    )
    priority = priority_column.selectbox(
        "Shipping priority",
        SHIPPING_PRIORITIES,
        index=SHIPPING_PRIORITIES.index(defaults["priority"]),
    )

    submitted = st.form_submit_button("Analyze My Shipment", type="primary")

if submitted:
    shipment = {
        "mode": mode,
        "origin_zip": origin_zip,
        "destination_zip": destination_zip,
        "weight": weight,
        "length": length,
        "width": width,
        "height": height,
        "shipping_date": shipping_date,
        "deliver_by": deliver_by,
        "priority": priority,
    }
    errors = validate_shipment(shipment)
    for error in errors:
        st.error(error)
    if not errors:
        if saved and any(saved.get(field) != shipment[field]
                         for field in shipment if field not in ("priority", "deliver_by")):
            for key in ("rw_explored_service", "rw_weather_scenario"):
                st.session_state.pop(key, None)
        save_shipment(shipment)
        result = st.session_state.get("education_result")
        if result and result["shipment"] == saved and all(
            saved.get(field) == shipment[field] for field in shipment if field not in ("priority", "deliver_by")
        ):
            result["shipment"] = get_saved_shipment().copy()
        st.session_state["education_open"] = True
        st.session_state["education_mode"] = True
        st.switch_page("app_pages/ml_predictions.py")
