"""Automatic educational shipment dashboard using the pinned model bundle."""

import gzip
import json
import sqlite3

import altair as alt
import pandas as pd
import pydeck as pdk
import skops.io
import streamlit as st

from app_pages.education_advisories import render_advisories, render_conditions
from app_pages.education_history import viewer_history
from app_pages.premium_comparison import (
    compare, decision_hero, render_carriers, render_preference, service_text, services_table,
)
from src.education.geography import FIPS, resolve_state, states_for
from src.education.prediction import (
    DASHBOARD_WEATHER, SOURCE, SYNTHETIC_NOTICE, evaluate_shipment, option_key, service_name,
)
from src.education.pricing import price_label, retail_estimate
from src.education.public_data import REFERENCES, census_points
from src.state import get_saved_quotes, get_saved_shipment, shipment_summary
from src.us_simulation.lab import PUBLIC_MANIFEST_DIGEST, load_public_simulation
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


def render_shipment_map(shipment, origin_state, destination_state):
    st.subheader("Shipment map")
    origin, destination = shipment["origin_zip"], shipment["destination_zip"]
    data = census_points()
    points = {postal: data[postal] for postal, state in ((origin, origin_state), (destination, destination_state))
              if postal in data and state in states_for(postal)}
    missing = [code for code in dict.fromkeys((origin, destination)) if code not in points]
    if missing:
        st.caption(f"Map unavailable. No Census ZIP-area coordinates for {', '.join(missing)}.")
        return

    start, end = list(reversed(points[origin])), list(reversed(points[destination]))

    st.caption(f"Origin {origin} (teal) → Destination {destination} (red). "
               "The straight line is illustrative and connects Census ZIP-area centers. It does not show the carrier’s route.")
    if start == end:
        st.caption("Both endpoints share a ZIP-area center.")
    layers = [
        pdk.Layer("GeoJsonLayer", data=map_boundaries(), filled=True, stroked=True,
                  get_fill_color=[230, 238, 235], get_line_color=[170, 191, 190], line_width_min_pixels=1),
        pdk.Layer("LineLayer", data=[{"start": start, "end": end}], get_source_position="start",
                  get_target_position="end", get_color=[34, 83, 116], get_width=2),
        pdk.Layer("ScatterplotLayer", data=[
            {"position": start, "label": f"Origin {origin}", "color": [15, 118, 110]},
            {"position": end, "label": f"Destination {destination}", "color": [166, 54, 45]},
        ] if start != end else [{"position": start, "label": f"Origin and destination {origin}",
                                  "color": [15, 118, 110]}],
                  get_position="position", get_fill_color="color", get_radius=7, radius_units="pixels", radius_min_pixels=5, radius_max_pixels=7,
                  stroked=True, get_line_color=[255, 255, 255], line_width_min_pixels=2, pickable=True),
    ]
    view = pdk.data_utils.compute_view([start, end])
    view.zoom = min(10, view.zoom - 1)
    st.pydeck_chart(pdk.Deck(layers=layers, initial_view_state=view, map_provider=None, map_style=None,
                             tooltip={"text": "{label}"}), height=270)
    st.caption("Source · U.S. Census cartographic boundaries and ZIP-area centers.")


@st.cache_data(show_spinner=False)
def map_boundaries():
    with gzip.open(REFERENCES / "census_state_boundaries_2024.geojson.gz", "rt", encoding="utf-8") as source:
        return json.load(source)


def render_retail_without_model(shipment):
    prices = [(service, retail_estimate(shipment, "USPS", service))
              for service in ("GROUND_ADVANTAGE", "PRIORITY_MAIL")]
    if any(price for _, price in prices):
        st.subheader("Published USPS retail estimates")
        st.write("Ranges cover zones 1–8 and assume standard rectangular parcels. "
                 "UPS and FedEx estimates are unavailable.")
        for service, price in prices:
            if price:
                st.markdown(f"{service_name('USPS', service)} · {price_label(price)} · "
                            f"[worksheet dated {price['revision']}]({price['source']})")


def render():
    st.title("Delivery Dashboard")
    shipment = get_saved_shipment()
    if not shipment:
        st.info("Enter a shipment in Shipment Planner to see results.")
        st.page_link("app_pages/shipment_input.py", label="Open Shipment Planner", icon=":material/inventory_2:")
        return
    top = st.container()
    details = st.expander("Shipment details")
    with details:
        st.code(shipment_summary(shipment), language=None)
        st.page_link("app_pages/shipment_input.py", label="Edit shipment")
    origin, destination = resolve_locations(shipment)
    if origin is None or destination is None:
        st.info("Confirm the state for the unresolved ZIP once to continue. A Census ZIP area is not address verification.")
        return
    if origin not in LOCATIONS or destination not in LOCATIONS:
        st.info("One or both states are outside the synthetic model’s coverage. Manual carrier quotes are still available.")
        render_retail_without_model(shipment)
        render_shipment_map(shipment, origin, destination)
        render_conditions(shipment, origin, destination)
        return
    saved = st.session_state.get("education_result")
    if not saved or (saved["shipment"], saved["origin"], saved["destination"]) != (shipment, origin, destination):
        st.session_state.pop("education_result", None)
        try:
            with st.spinner("Analyzing carrier services and weather scenarios…"):
                models, report = st.cache_resource(load_public_simulation)()
                options = evaluate_shipment(models, shipment, origin, destination)
        except (ValueError, OSError, KeyError, OverflowError, skops.io.exceptions.UntrustedTypesFoundException) as error:
            st.error(str(error) if isinstance(error, ValueError) else "The educational model is unavailable.")
            render_retail_without_model(shipment)
            render_conditions(shipment, origin, destination)
            return
        saved = {
            "shipment": shipment.copy(), "origin": origin, "destination": destination,
            "options": options, "weather": "Clear", "speed": None, "evaluation": report["objectives"],
        }
        st.session_state["education_result"] = saved

    # Reserve the first result position for the recommendation, above shipment details.
    with top:
        show_result(saved)


def render_weather_scenarios(service):
    st.subheader("Explore modeled weather")
    st.caption(f"{service_text(service)} · Compare each scenario with clear conditions.")
    metric, scenario = st.columns([1, 1])
    measure = metric.radio("Chart measure", ("Delivery Time", "Delay Risk"), horizontal=True, key="rw_weather_measure")
    selected_weather = scenario.selectbox("Weather scenario", DASHBOARD_WEATHER, key="rw_weather_scenario")
    baseline = service["normal"]
    rows = pd.DataFrame([
        {
            "Scenario": name, "Days": case["days"], "Risk (%)": case["delay_risk"] * 100,
            "Extra days": case["days"] - baseline["days"],
            "Risk change (pp)": (case["delay_risk"] - baseline["delay_risk"]) * 100,
        }
        for name, case in service["scenarios"].items()
    ])
    duration = measure == "Delivery Time"
    field = "Days" if duration else "Risk (%)"
    x = alt.X(f"{field}:Q", title="Modeled delivery days" if duration else "Synthetic deadline-miss risk (%)",
              scale=alt.Scale(zero=True) if duration else alt.Scale(domain=[0, 100]))
    chart = alt.Chart(rows).mark_bar(cornerRadiusEnd=6, height=18).encode(
        y=alt.Y("Scenario:N", sort=list(DASHBOARD_WEATHER), title=None,
                axis=alt.Axis(labelLimit=165, labelPadding=8)),
        x=x,
        color=alt.Color("Scenario:N", scale=alt.Scale(
            domain=list(DASHBOARD_WEATHER),
            range=["#18776a", "#3067ae", "#6554a3", "#137786", "#aa5b14"],
        ), legend=None),
        opacity=alt.condition(alt.datum.Scenario == selected_weather, alt.value(1), alt.value(.62)),
        tooltip=["Scenario:N", alt.Tooltip("Days:Q", title="Modeled days", format=".2f"),
                 alt.Tooltip("Risk (%):Q", title="Modeled risk (%)", format=".1f"),
                 alt.Tooltip("Extra days:Q", format="+.2f"), alt.Tooltip("Risk change (pp):Q", format="+.1f")],
    ).properties(height=188, description="Synthetic modeled delivery results by weather scenario.")
    st.altair_chart(chart)
    case = service["scenarios"][selected_weather]
    with st.container(border=True):
        st.write(f"**{selected_weather}** · {case['days']:.1f} modeled days · {case['delay_risk']:.1%} synthetic deadline-miss risk")
        st.caption(f"Change from clear · {case['days'] - baseline['days']:+.1f} days · "
                   f"{100 * (case['delay_risk'] - baseline['delay_risk']):+.1f} percentage points")
    return selected_weather, rows


def show_result(result):
    shipment, options = result["shipment"], result["options"]
    quotes = get_saved_quotes()
    ranked, reason, quotes_by_service = compare(result, quotes)
    winner = next(iter(ranked), None)
    decision_hero(result, winner, reason, quotes_by_service)
    st.warning(SYNTHETIC_NOTICE)
    actions = st.columns(4) if shipment["mode"] == "Business" else st.columns(3)
    actions[0].page_link("app_pages/recommendations.py", label="Ask RouteWise", icon=":material/forum:")
    actions[1].page_link("app_pages/carrier_rates.py", label="Carrier quotes", icon=":material/compare_arrows:")
    actions[2].page_link("app_pages/shipment_input.py", label="Edit shipment", icon=":material/edit:")
    if shipment["mode"] == "Business":
        actions[3].page_link("app_pages/business_analytics.py", label="Business overview",
                             icon=":material/monitoring:", help="Spending, carrier usage, actual delivery and tracking")
    render_preference(shipment, "delivery")
    selected = render_carriers(result, quotes, ranked, quotes_by_service, winner, "delivery")
    result["selected"] = option_key(selected)
    with st.expander("Compare All Services"):
        st.dataframe(services_table(options, ranked, quotes_by_service), hide_index=True)
    retail = [option for option in options if option.get("retail")]
    if retail:
        with st.expander("How retail estimates were calculated"):
            st.write("Ranges span USPS zones 1–8 because the official zone for this ZIP pair was not verified. "
                     "They assume a standard rectangular parcel and include applicable size fees. "
                     "Optional services and special handling are excluded.")
            for option in retail:
                estimate = option["retail"]
                st.write(f"{service_text(option)} · {price_label(estimate)} · "
                         f"{estimate['bracket']} {estimate['unit']} billed bracket · "
                         f"${estimate['fee_cents'] / 100:.2f} size fees · worksheet dated {estimate['revision']}")
                st.markdown(f"[USPS published retail table]({estimate['source']})")
    render_shipment_map(shipment, result["origin"], result["destination"])
    render_conditions(shipment, result["origin"], result["destination"],
                      arrival_window=selected["window"], arrival_service=service_text(selected))
    render_advisories(result["origin"], result["destination"])
    weather, scenario_rows = render_weather_scenarios(selected)
    render_save(result, selected, weather, quotes_by_service)
    with st.expander("How Predictions Work"):
        st.write(
            f"The model uses a {distance_miles(result['origin'], result['destination']):,.0f}-mile state reference "
            "distance, packed weight and dimensions, simulated calendars, service categories, and weather assumptions. "
            "Each risk is conditional on simulated delivery and that service’s own modeled deadline."
        )
        probability = selected["scenarios"][weather]
        low, high = probability["interval"]
        st.write(f"{service_text(selected)} · {weather} · {low:.1f}–{high:.1f} nominal interval (days) · "
                 f"Modeled deadline {selected['deadline']}.")
        st.markdown("[Public-data sources, assumptions and synthetic evaluation]"
                    "(https://github.com/sixteenamd/RouteWise-AI/blob/main/PUBLIC_SHIPPING_DATA.md)")
        duration, delay = result["evaluation"]["duration"], result["evaluation"]["delay"]
        for label, segment in (("2025 synthetic holdout", "holdout"), ("Synthetic stress test", "stress")):
            st.write(f"{label} · {duration[segment]['mae_days']:.2f} days MAE · "
                     f"{duration[segment]['interval_holdout_coverage']:.1%} interval coverage · "
                     f"{delay[segment]['brier']:.3f} Brier score.")
        st.caption("Disruption makes the nominal interval less reliable.")
        st.dataframe(scenario_rows.round(2), hide_index=True)
        st.table([{"Service": service_text(item), "Historical simulation proxy": item["proxy_date"]}
                  for item in options])


def render_save(result, chosen, weather, quotes_by_service):
    st.subheader("Save a shipping decision")
    shipment = result["shipment"]
    with st.form("rw_save_decision"):
        st.write(f"**{service_text(chosen)}** · {weather}")
        paid = st.number_input("Actual price paid (USD), if known", min_value=0.0, max_value=100000.0, value=None)
        saved = st.form_submit_button("Save shipment decision", type="primary", icon=":material/bookmark:")
    if saved:
        matched_price = quotes_by_service.get(option_key(chosen), (None, None))[1]
        case = chosen["scenarios"][weather]
        try:
            viewer_history().save({
                "shipment": shipment | {"shipping_date": shipment["shipping_date"].isoformat()},
                "origin_state": result["origin"], "destination_state": result["destination"],
                "carrier": chosen["carrier"], "service": chosen["service"], "weather": weather,
                "duration": case["days"], "delay_risk": case["delay_risk"],
                "price": paid if paid is not None else matched_price,
                "price_basis": "User-recorded payment" if paid is not None else "User-entered quote",
                "source": SOURCE, "model": PUBLIC_MANIFEST_DIGEST,
            })
            st.success("Saved. Open My Shipments to review it.")
        except (ValueError, OSError, sqlite3.Error):
            st.error("Shipment history could not be saved. Try again from this dashboard.")
    st.page_link("app_pages/business_analytics.py", label="Open My Shipments", icon=":material/history:")
