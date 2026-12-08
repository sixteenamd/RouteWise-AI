"""Automatic educational shipment dashboard using the pinned model bundle."""

import sqlite3
from datetime import date
from urllib.parse import quote

import altair as alt
import pandas as pd
import pydeck as pdk
import skops.io
import streamlit as st

from app_pages.education_advisories import render_advisories, render_conditions
from app_pages.education_history import viewer_history
from src.education.geography import FIPS, resolve_state, states_for
from src.education.prediction import (
    DASHBOARD_WEATHER, SOURCE, SYNTHETIC_NOTICE, cheapest_details, evaluate_shipment, option_key, price_matches,
    rank_options, service_name,
)
from src.education.pricing import price_label, retail_estimate
from src.education.public_data import census_points
from src.state import get_saved_quotes, get_saved_shipment, save_shipment, shipment_summary
from src.us_simulation.lab import PUBLIC_MANIFEST_DIGEST, load_public_simulation
from src.us_simulation.simulator import LOCATIONS, distance_miles
from src.validation import SHIPPING_PRIORITIES

METRIC_STYLE = """
<style>
.st-key-decision_metrics [data-testid="stMetric"] {
    background: #FFFFFF;
    color: #172B45;
}
.st-key-decision_metrics [data-testid="stMetricValue"] {
    color: #172B45;
    font-size: clamp(1.35rem, 1.8vw, 1.65rem);
}
.st-key-decision_metrics [data-testid="stMetricValue"],
.st-key-decision_metrics [data-testid="stMetricValue"] * {
    white-space: normal;
    overflow-wrap: anywhere;
    overflow: visible;
    text-overflow: clip;
}
</style>
"""


def arrival_label(window):
    start, end = map(date.fromisoformat, window)
    if (start.year, start.month) == (end.year, end.month):
        return f"{start:%b} {start.day}–{end.day}, {start.year}"
    return f"{start:%b} {start.day}, {start.year} – {end:%b} {end.day}, {end.year}"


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


def render_shipment_map(shipment):
    st.subheader("Shipment overview")
    origin, destination = shipment["origin_zip"], shipment["destination_zip"]
    points = census_points()
    missing = [code for code in dict.fromkeys((origin, destination)) if code not in points]
    if missing:
        st.caption(f"Map unavailable. No Census ZIP-area coordinates for {', '.join(missing)}.")
        return

    start, end = list(reversed(points[origin])), list(reversed(points[destination]))

    def pin(position, label, color):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="72" height="104" viewBox="0 0 18 26">'
               '<path d="M9 25C7 21 1 14 1 9a8 8 0 1 1 16 0c0 5-6 12-8 16Z" '
               f'fill="{color}"/></svg>')
        icon = {"url": "data:image/svg+xml," + quote(svg, safe=""), "width": 72, "height": 104,
                "anchorX": 36, "anchorY": 100}
        return {"position": position, "label": label, "icon": icon}

    layers = []
    if start == end:
        markers = [pin(start, f"Origin {origin} · Destination {destination}", "#0f766e")]
        st.caption(f"Origin {origin} and destination {destination} share a ZIP-area center.")
    else:
        markers = [pin(start, f"Origin · {origin}", "#0f766e"),
                   pin(end, f"Destination · {destination}", "#c0392b")]
        layers.append(pdk.Layer("LineLayer", data=[{"start": start, "end": end}],
                                get_source_position="start", get_target_position="end",
                                get_color=[71, 85, 105, 160], get_width=1))
        st.caption(f"Origin {origin} (teal) → Destination {destination} (red). "
                   "The line connects ZIP-area centers. The carrier’s route may vary.")

    layers.append(pdk.Layer("IconLayer", data=markers, get_position="position", get_icon="icon",
                            get_size=3, size_units="pixels", pickable=True))
    view = pdk.data_utils.compute_view([start, end])
    view.zoom = min(11, view.zoom - 1)
    st.pydeck_chart(pdk.Deck(layers=layers, initial_view_state=view, map_style="light",
                             tooltip={"text": "{label}"}), height=320)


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
        render_retail_without_model(shipment)
        render_conditions(shipment, origin, destination)
        return
    saved = st.session_state.get("education_result")
    if not saved or (saved["shipment"], saved["origin"], saved["destination"]) != (shipment, origin, destination):
        st.session_state.pop("education_result", None)
        try:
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

    show_result(saved)


def show_result(result):
    shipment, options = result["shipment"], result["options"]
    quotes = get_saved_quotes()
    st.session_state.setdefault("education_comparison_priority", shipment["priority"])
    priority = st.selectbox("Compare by", SHIPPING_PRIORITIES, key="education_comparison_priority")
    if priority != shipment["priority"]:
        shipment = shipment | {"priority": priority}
        save_shipment(shipment)
        result["shipment"] = shipment
    ranked, reason = rank_options(options, quotes, shipment, result["speed"])
    winner = next(iter(ranked), None)
    if winner:
        result["selected"] = option_key(winner)
    else:
        result["selected"] = option_key(min(options, key=lambda item: item["normal"]["days"]))
    focus = next(option for option in options if option_key(option) == result["selected"])
    baseline = focus["normal"]
    low, high = baseline["interval"]
    quotes_by_service = price_matches(options, quotes, shipment)
    selected_quote = quotes_by_service.get(option_key(focus)) if winner else None
    selected_price = focus.get("retail") if winner else None
    recommendation_label = "Recommended modeled service"
    if priority == "Cheapest" and winner:
        recommendation_label = "Comparable entered quotes" if selected_quote else "USPS retail comparison"
    if not winner:
        price_metric = ("Price comparison", "See prices by source")
    elif selected_quote:
        price_metric = ("Entered quote total", f"${selected_quote[1]:.2f}")
    else:
        price_metric = ("Published retail estimate", price_label(selected_price))
    st.markdown(METRIC_STYLE, unsafe_allow_html=True)
    metrics = (
        (recommendation_label, service_name(*option_key(winner)) if winner else "No overall cheapest"),
        price_metric,
        ("Clear-weather duration", f"{baseline['days']:.1f} days"),
        ("Synthetic deadline-miss risk", f"{baseline['delay_risk']:.1%}"),
        ("Illustrative arrival window", arrival_label(focus["window"])),
        ("Nominal simulation interval", f"{low:.1f}–{high:.1f} days"),
    )
    with st.container(key="decision_metrics"):
        for column, (label, value) in zip(st.columns(3) + st.columns(3), metrics):
            column.metric(label, value, border=True)
    st.write(reason)
    if priority == "Cheapest":
        for detail in cheapest_details(options, quotes, shipment, result["speed"]):
            st.text(detail)
    if not winner:
        st.caption(f"The clear-weather figures show {service_name(*option_key(focus))}, the shortest modeled service.")
    st.caption(f"Modeled deadline for the displayed service · {focus['deadline']}")

    render_shipment_map(shipment)

    st.subheader("Supported carrier services")
    ranks = {option_key(option): index for index, option in enumerate(ranked, 1)}
    st.dataframe([
        {
            "Rank": str(ranks[option_key(option)]) if option_key(option) in ranks else "—",
            "Service": service_name(*option_key(option)),
            "Clear (days)": round(option["normal"]["days"], 1),
            "Synthetic deadline risk": f"{option['normal']['delay_risk']:.1%}",
            "USPS retail estimate": price_label(option.get("retail")),
            "Eligible entered quote": f"${quotes_by_service[option_key(option)][1]:.2f}"
            if option_key(option) in quotes_by_service else "Unknown",
        }
        for option in sorted(options, key=lambda option: ranks.get(option_key(option), len(options) + 1))
    ], hide_index=True)
    retail = [option for option in options if option.get("retail")]
    if retail:
        with st.expander("How retail estimates were calculated"):
            st.write("Ranges span USPS zones 1–8 because the official zone for this ZIP pair was not verified. "
                     "They assume a standard rectangular parcel and include applicable size fees. "
                     "Optional services and special handling are excluded.")
            for option in retail:
                estimate = option["retail"]
                st.write(f"{service_name(*option_key(option))} · {price_label(estimate)} · "
                         f"{estimate['bracket']} {estimate['unit']} billed bracket · "
                         f"${estimate['fee_cents'] / 100:.2f} size fees · worksheet dated {estimate['revision']}")
                st.markdown(f"[USPS published retail table]({estimate['source']})")
    else:
        st.caption("Published estimates are unavailable for these inputs. Check an official carrier calculator for a quote.")
    render_conditions(shipment, result["origin"], result["destination"], arrival_window=focus["window"])
    render_advisories(result["origin"], result["destination"])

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
                domain=list(DASHBOARD_WEATHER), range=["#0F766E", "#2563EB", "#6554B7", "#167D91", "#B45309"],
            ), legend=None),
            tooltip=["Scenario:N", alt.Tooltip("Days:Q", format=".2f"), alt.Tooltip("Risk (%):Q", format=".1f"),
                     alt.Tooltip("Extra days:Q", format="+.2f"), alt.Tooltip("Risk change (pp):Q", format="+.1f")],
        ).properties(height=180)
        col.altair_chart(chart)
    st.dataframe(rows.round(2), hide_index=True)

    with st.expander("Model assumptions"):
        st.write(
            f"The model uses a {distance_miles(result['origin'], result['destination']):,.0f}-mile state reference "
            "distance, packed weight and dimensions, simulated calendars, service categories, and weather assumptions. "
            "Each risk is conditional on simulated delivery and that service’s own modeled deadline. Real alerts do "
            "not change the model automatically."
        )
        st.markdown("[Public-data sources, assumptions and synthetic evaluation]"
                    "(https://github.com/sixteenamd/RouteWise-AI/blob/main/PUBLIC_SHIPPING_DATA.md)")
        duration = result["evaluation"]["duration"]
        delay = result["evaluation"]["delay"]
        st.write(f"2025 synthetic holdout · {duration['holdout']['mae_days']:.2f} days MAE · "
                 f"{duration['holdout']['interval_holdout_coverage']:.1%} interval coverage · "
                 f"{delay['holdout']['brier']:.3f} Brier score.")
        st.write(f"Synthetic stress test · {duration['stress']['mae_days']:.2f} days MAE · "
                 f"{duration['stress']['interval_holdout_coverage']:.1%} interval coverage · "
                 f"{delay['stress']['brier']:.3f} Brier score. Disruption makes the nominal interval less reliable.")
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
            st.error("Shipment history could not be saved.")
    st.page_link("app_pages/business_analytics.py", label="Open My Shipments")
