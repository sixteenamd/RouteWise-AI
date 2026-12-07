from datetime import date

import streamlit as st

from src.validation import SHIPPING_PREFERENCE_DEFAULTS


def get_saved_shipment():
    return st.session_state.get("shipment")


def save_shipment(shipment):
    previous = get_saved_shipment()
    if previous and any(
        previous.get(field, SHIPPING_PREFERENCE_DEFAULTS.get(field)) != shipment[field]
        for field in shipment if field not in ("priority", "speed")
    ):
        save_quotes([])
        for key in list(st.session_state):
            if key.startswith("quote_"):
                del st.session_state[key]
    st.session_state["shipment"] = shipment.copy()


def shipment_form_values():
    shipment = get_saved_shipment()
    if shipment is not None:
        return SHIPPING_PREFERENCE_DEFAULTS | shipment

    return {
        **SHIPPING_PREFERENCE_DEFAULTS,
        "mode": "Personal",
        "origin_zip": "66083",
        "destination_zip": "80202",
        "weight": 8.0,
        "length": 14.0,
        "width": 10.0,
        "height": 8.0,
        "shipping_date": date.today(),
        "priority": "Balanced",
    }


def shipment_summary(shipment):
    return (
        f"Origin ZIP: {shipment['origin_zip']}\n"
        f"Destination ZIP: {shipment['destination_zip']}\n"
        f"Weight: {shipment['weight']:g} lb\n"
        f"Dimensions (L × W × H): {shipment['length']:g} × {shipment['width']:g} × {shipment['height']:g} in\n"
        f"Shipping date: {shipment['shipping_date'].isoformat()}\n"
        f"Shipping mode: {shipment['mode']}\n"
        f"Preference: {shipment['priority']}\n"
        f"Delivery address type: {shipment.get('destination_type', SHIPPING_PREFERENCE_DEFAULTS['destination_type'])}\n"
        f"Tender: {shipment.get('tender', SHIPPING_PREFERENCE_DEFAULTS['tender'])}\n"
        f"Desired speed: {shipment.get('speed', SHIPPING_PREFERENCE_DEFAULTS['speed'])}"
    )


def get_saved_quotes():
    return st.session_state.get("carrier_quotes", [])


def save_quotes(quotes):
    st.session_state["carrier_quotes"] = list(quotes)
