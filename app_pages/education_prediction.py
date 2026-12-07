"""Automatic educational shipment dashboard using the pinned model bundle."""

import sqlite3

import altair as alt
import pandas as pd
import skops.io
import streamlit as st

from app_pages.education_advisories import render_advisories
from app_pages.education_history import viewer_history
from src.education.geography import FIPS, resolve_state, states_for
from src.education.prediction import (
    DASHBOARD_WEATHER, SOURCE, SYNTHETIC_NOTICE, evaluate_shipment, option_key,
    price_matches, recommendation, service_name,
)
from src.state import get_saved_quotes, get_saved_shipment, shipment_summary
from src.us_simulation.lab import MANIFEST_DIGEST, load_simulation
from src.us_simulation.simulator import LOCATIONS, distance_miles


def resolve_locations(shipment):
    confirmations = st.session_state.setdefault("education_zip_confirmations", {})
    locations = []
    for side in ("origin", "destination"):
        postal = shipment[f"{side}_zip"]
        state = resolve_state(postal, confirmations.get(postal))
        if state is None:
            options = states_for(postal) or tuple(sorted(FIPS.values()))
            state = st.selectbox(f"Confirm {side} state for ZIP {postal}", options, index=None,
                                 key=f"education_state_{side}_{postal}")
            if state:
                confirmations[postal] = state
        locations.append(state)
    return locations


def render():
    st.title("Delivery Dashboard")
    st.warning(SYNTHETIC_NOTICE)
    a, b, c = st.columns(3)
    a.page_link("app_pages/shipment_input.py", label="Edit shipment")
    b.page_link("app_pages/carrier_rates.py", label="Compare carriers")
    c.page_link("app_pages/recommendations.py", label="Ask RouteWise")
    shipment = get_saved_shipment()
    if not shipment:
        st.info("Enter a shipment in Shipment Planner to see results.")
        return
    with st.expander("Shipment details"):
        st.code(shipment_summary(shipment), language=None)
    origin, destination = resolve_locations(shipment)
    if origin is None or destination is None:
        st.info("Confirm the state for the unresolved ZIP once to continue. A Census ZIP area is not address verification.")
        return
    st.caption(f"{shipment['origin_zip']} ({origin}) → {shipment['destination_zip']} ({destination})"
               f" · {shipment['weight']:g} lb · ships {shipment['shipping_date']}")
    if origin not in LOCATIONS or destination not in LOCATIONS:
        st.info("One or both states are outside the synthetic model’s coverage. Manual carrier quotes are still available.")
        return
    saved = st.session_state.get("education_result")
    if not saved or (saved["shipment"], saved["origin"], saved["destination"]) != (shipment, origin, destination):
        st.session_state.pop("education_result", None)
        try:
            models, _ = st.cache_resource(load_simulation)()
            options = evaluate_shipment(models, shipment, origin, destination)
        except (ValueError, OSError, KeyError, OverflowError, skops.io.exceptions.UntrustedTypesFoundException) as error:
            st.error(str(error) if isinstance(error, ValueError) else "The educational model is unavailable.")
            return
        saved = {
            "shipment": shipment.copy(), "origin": origin, "destination": destination,
            "options": options, "weather": "Clear", "speed": None,
        }
        st.session_state["education_result"] = saved

    show_result(saved)
    render_advisories(origin, destination)


def show_result(result):
    shipment, options = result["shipment"], result["options"]
    quotes = get_saved_quotes()
    winner, reason = recommendation(options, quotes, shipment, result["speed"])
    if winner:
        result["selected"] = option_key(winner)
    else:
        result["selected"] = option_key(min(options, key=lambda item: item["normal"]["days"]))
    focus = next(option for option in options if option_key(option) == result["selected"])
    baseline = focus["normal"]
    low, high = baseline["interval"]
    cols = st.columns(3) + st.columns(2)
    for column, label, value in zip(cols, (
        "Recommended modeled service", "Clear-weather duration", "Synthetic deadline-miss risk",
        "Illustrative arrival window", "Nominal simulation interval",
    ), (
        service_name(*option_key(winner)) if winner else "Price needed",
        f"{baseline['days']:.1f} days", f"{baseline['delay_risk']:.1%}",
        " – ".join(focus["window"]), f"{low:.1f}–{high:.1f} days",
    )):
        column.metric(label, value, border=True)
    st.write(reason)
    if not winner:
        st.caption(f"The clear-weather figures show {service_name(*option_key(focus))}, the shortest modeled service.")
    st.caption(f"Modeled deadline for the displayed service · {focus['deadline']}")

    st.subheader("Weather scenarios")
    displayed = st.selectbox("Service to explore", options, index=options.index(focus),
                             format_func=lambda item: service_name(*option_key(item)))
    rows = pd.DataFrame([
        {
            "Scenario": name, "Days": case["days"], "Risk (%)": case["delay_risk"] * 100,
            "Extra days": case["days"] - displayed["normal"]["days"],
            "Risk change (pp)": (case["delay_risk"] - displayed["normal"]["delay_risk"]) * 100,
        }
        for name, case in displayed["scenarios"].items()
    ])
    for col, measure in zip(st.columns(2), ("Days", "Risk (%)")):
        chart = alt.Chart(rows).mark_bar(cornerRadiusEnd=5).encode(
            y=alt.Y("Scenario:N", sort=list(DASHBOARD_WEATHER), title=None),
            x=alt.X(f"{measure}:Q", title="Modeled days" if measure == "Days" else "Synthetic deadline risk (%)"),
            color=alt.Color("Scenario:N", scale=alt.Scale(
                domain=list(DASHBOARD_WEATHER), range=["#28B9AF", "#559BFF", "#8E9EFF", "#37C7B8", "#FFBB67"],
            ), legend=None),
            tooltip=["Scenario:N", alt.Tooltip("Days:Q", format=".2f"), alt.Tooltip("Risk (%):Q", format=".1f"),
                     alt.Tooltip("Extra days:Q", format="+.2f"), alt.Tooltip("Risk change (pp):Q", format="+.1f")],
        ).properties(height=180)
        col.altair_chart(chart)
    st.dataframe(rows.round(2), hide_index=True)

    st.subheader("Supported carrier services")
    prices = price_matches(options, quotes, shipment)
    st.dataframe([
        {
            "Service": service_name(*option_key(option)),
            "Clear (days)": round(option["normal"]["days"], 1),
            "Synthetic deadline risk": f"{option['normal']['delay_risk']:.1%}",
            "Comparable user price": f"${prices[option_key(option)][1]:.2f}" if option_key(option) in prices else "Unknown",
        }
        for option in options
    ], hide_index=True)
    with st.expander("Model assumptions"):
        st.write(
            f"The model uses a {distance_miles(result['origin'], result['destination']):,.0f}-mile state reference "
            "distance, packed weight and dimensions, simulated calendars, service categories, and weather assumptions. "
            "Each risk is conditional on simulated delivery and that service’s own modeled deadline. Real alerts do "
            "not change the model automatically."
        )
        st.table([
            {"Service": service_name(*option_key(item)), "Historical simulation proxy": item["proxy_date"]}
            for item in options
        ])
    st.subheader("Save a shipping decision")
    chosen = st.selectbox("Service to save", options, index=options.index(focus),
                          format_func=lambda item: service_name(*option_key(item)))
    weather = st.selectbox("Scenario to save", DASHBOARD_WEATHER)
    paid = st.number_input("Actual price paid (USD), if known", min_value=0.0, max_value=100000.0, value=None)
    if st.button("Save shipment decision", type="primary"):
        matched_price = prices.get(option_key(chosen), (None, None))[1]
        case = chosen["scenarios"][weather]
        try:
            viewer_history().save({
                "shipment": shipment | {"shipping_date": shipment["shipping_date"].isoformat()},
                "origin_state": result["origin"], "destination_state": result["destination"],
                "carrier": chosen["carrier"], "service": chosen["service"], "weather": weather,
                "duration": case["days"], "delay_risk": case["delay_risk"],
                "price": paid if paid is not None else matched_price,
                "price_basis": "User-recorded payment" if paid is not None else "User-entered quote",
                "source": SOURCE, "model": MANIFEST_DIGEST,
            })
            st.success("Saved. Open My Shipments to review it.")
        except (ValueError, OSError, sqlite3.Error):
            st.error("Shipment history could not be saved.")
    st.page_link("app_pages/business_analytics.py", label="Open My Shipments")
