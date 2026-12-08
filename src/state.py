from datetime import date

import streamlit as st


def get_saved_shipment():
    return st.session_state.get("shipment")


def save_shipment(shipment):
    shipment = shipment.copy()
    if shipment.get("deliver_by") is None:
        shipment.pop("deliver_by", None)
    previous = get_saved_shipment()
    if previous and any(previous.get(field) != shipment[field] for field in shipment if field not in ("priority", "deliver_by")):
        save_quotes([])
        for key in list(st.session_state):
            if key.startswith("quote_"):
                del st.session_state[key]
    st.session_state["shipment"] = shipment


def shipment_form_values():
    shipment = get_saved_shipment()
    if shipment is not None:
        return shipment

    return {
        "mode": "Personal",
        "origin_zip": "90210",
        "destination_zip": "80202",
        "weight": 8.0,
        "length": 14.0,
        "width": 10.0,
        "height": 8.0,
        "shipping_date": date.today(),
        "priority": "Balanced",
        "deliver_by": None,
    }


def shipment_summary(shipment):
    deadline = shipment.get("deliver_by")
    delivery = f"Deliver by: {deadline.isoformat()} (destination local date)\n" if deadline else ""
    return (
        f"Origin ZIP: {shipment['origin_zip']}\n"
        f"Destination ZIP: {shipment['destination_zip']}\n"
        f"Weight: {shipment['weight']:g} lb\n"
        f"Dimensions (L × W × H): {shipment['length']:g} × {shipment['width']:g} × {shipment['height']:g} in\n"
        f"Shipping date: {shipment['shipping_date'].isoformat()}\n"
        f"{delivery}"
        f"Shipping mode: {shipment['mode']}\n"
        f"Preference: {shipment['priority']}"
    )


def get_saved_quotes():
    return st.session_state.get("carrier_quotes", [])


def save_quotes(quotes):
    st.session_state["carrier_quotes"] = list(quotes)
