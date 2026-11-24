from datetime import date

import streamlit as st


def get_saved_shipment():
    return st.session_state.get("shipment")


def save_shipment(shipment):
    st.session_state["shipment"] = shipment.copy()


def shipment_form_values():
    shipment = get_saved_shipment()
    if shipment is not None:
        return shipment

    return {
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
