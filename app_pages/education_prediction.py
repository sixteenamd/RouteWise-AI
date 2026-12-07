"""The interactive educational parcel workflow."""

import sqlite3

import skops.io
import streamlit as st

from app_pages.education_advisories import render_advisories
from app_pages.education_history import render_history, viewer_history
from src.education.prediction import (
    SOURCE, SYNTHETIC_NOTICE, model_comparison, price_matches, recommendation, service_name,
)
from src.state import get_saved_quotes, get_saved_shipment
from src.us_simulation.lab import MANIFEST_DIGEST, load_simulation
from src.us_simulation.simulator import LOCATIONS, SERVICE_DAYS, WEATHER, distance_miles


def render():
    st.title("Predict delivery")
    st.warning(SYNTHETIC_NOTICE)
    st.page_link("app_pages/shipment_input.py", label="Enter or edit shipment")
    st.page_link("app_pages/carrier_rates.py", label="Enter or compare carrier quotes")
    st.page_link("app_pages/recommendations.py", label="Ask RouteWise AI")
    shipment = get_saved_shipment()
    store = viewer_history()
    if not shipment:
        render_history(store)
        st.info("Save a shipment to run an educational prediction.")
        return
    st.caption(
        f"{shipment['origin_zip']} → {shipment['destination_zip']} · {shipment['weight']:g} lb · "
        f"Ship {shipment['shipping_date']} · {shipment['priority']} preference"
    )
    defaults = st.session_state.get("education_defaults", {})
    states = list(LOCATIONS)
    services = list(SERVICE_DAYS)
    weather_choices = list(WEATHER)
    with st.form("education_prediction"):
        st.caption("Confirm the state for each ZIP. The model uses state reference points and covers the states listed here.")
        origin = st.selectbox("Origin ZIP state", states, index=(
            states.index(defaults["origin"]) if "origin" in defaults else None
        ), key="education_origin")
        destination = st.selectbox("Destination ZIP state", states, index=(
            states.index(defaults["destination"]) if "destination" in defaults else None
        ), key="education_destination")
        selected = st.selectbox("Carrier and service", services, format_func=lambda selection: service_name(*selection),
                                index=services.index(defaults.get("service", services[0])), key="education_service")
        weather = st.selectbox("Disruption scenario", weather_choices,
                               index=weather_choices.index(defaults.get("weather", "Snowstorm")), key="education_weather")
        speed_choice = st.selectbox("Desired speed", ("Any speed", "Within 2 calendar days", "Within 5 calendar days"))
        submitted = st.form_submit_button("Predict & compare", type="primary")
    if submitted:
        st.session_state.pop("education_result", None)
        try:
            models, _ = st.cache_resource(load_simulation)()
            options = model_comparison(models, shipment, origin, destination, selected, weather)
        except (ValueError, OSError, KeyError, OverflowError, skops.io.exceptions.UntrustedTypesFoundException) as error:
            st.error(str(error) if isinstance(error, ValueError) else "The simulation bundle or date is unavailable.")
        else:
            st.session_state["education_result"] = {
                "shipment": shipment.copy(), "origin": origin, "destination": destination,
                "selected": selected, "weather": weather, "options": options,
                "speed": {"Within 2 calendar days": 2, "Within 5 calendar days": 5}.get(speed_choice),
            }
    saved = st.session_state.get("education_result")
    if saved and saved["shipment"] == shipment:
        show_result(saved, store)
    render_advisories(origin, destination)
    render_history(store)


def show_result(result, store):
    shipment = result["shipment"]
    options = result["options"]
    option = next(item for item in options if (item["carrier"], item["service"]) == result["selected"])
    normal, scenario = option["normal"], option["scenario"]
    st.subheader(service_name(*result["selected"]))
    st.caption(f"Modeled route · {result['origin']} → {result['destination']}")
    normal_heading, weather_heading = st.columns(2)
    for column, title, case in ((normal_heading, "Clear weather", normal),
                                 (weather_heading, result["weather"], scenario)):
        column.markdown(f"**{title}**")
        column.metric("Modeled delivery duration", f"{case['days']:.1f} days")
        column.metric("Modeled deadline-miss probability", f"{case['delay_risk']:.1%}")
        lo, hi = case["interval"]
        column.write(f"Nominal 90% simulated interval · {lo:.1f}–{hi:.1f} days")
    st.write(f"Illustrative arrival window · {option['window'][0]} through {option['window'][1]}")
    st.caption(
        f"Modeled deadline · {option['deadline']} on the entered calendar. The model used "
        f"{option['proxy_date']} as its historical simulation date and shifted the result onto "
        f"{shipment['shipping_date']}. The interval and risk apply among simulated deliveries."
    )
    with st.expander("What influences this prediction?"):
        st.write(
            f"The model uses a {distance_miles(result['origin'], result['destination']):,.0f}-mile "
            "state-based distance proxy, package weight and dimensions, service category, "
            "calendar and chosen weather. The displayed deadline comes from the synthetic service rules. "
            "Current alerts are separate context and do not change the model automatically."
        )
    quotes = get_saved_quotes()
    winner, reason = recommendation(options, quotes, shipment, result["speed"])
    st.subheader("Compare modeled options")
    st.write(f"{service_name(winner['carrier'], winner['service'])}. {reason}" if winner else reason)
    prices = price_matches(options, quotes, shipment)
    st.table([
        {
            "Modeled service": service_name(item["carrier"], item["service"]),
            "Comparable user price": f"${prices[item['carrier']][1]:.2f}" if item["carrier"] in prices else "Unknown",
            "Modeled days": f"{item['scenario']['days']:.1f}",
            "Modeled deadline risk": f"{item['scenario']['delay_risk']:.1%}",
        }
        for item in options
    ])
    st.caption("Modeled deadline risks use each service’s own synthetic deadline. Consult the carrier for a live commitment.")
    chosen = st.selectbox("Decision to save", options, format_func=lambda item: service_name(item["carrier"], item["service"]))
    paid = st.number_input("Actual price paid (USD), if known", min_value=0.0, max_value=100000.0, value=None)
    matched_price = prices.get(chosen["carrier"], (None, None))[1]
    if st.button("Save shipment decision"):
        try:
            store.save({
                "shipment": shipment | {"shipping_date": shipment["shipping_date"].isoformat()},
                "origin_state": result["origin"], "destination_state": result["destination"],
                "carrier": chosen["carrier"], "service": chosen["service"], "weather": result["weather"],
                "duration": chosen["scenario"]["days"], "delay_risk": chosen["scenario"]["delay_risk"],
                "price": paid if paid is not None else matched_price,
                "price_basis": "User-recorded payment" if paid is not None else "User-entered quote",
                "source": SOURCE, "model": MANIFEST_DIGEST,
            })
            st.success("Saved to your shipment history.")
        except (ValueError, OSError, sqlite3.Error):
            st.error("Shipment history could not be saved.")
