"""Automatic educational shipment dashboard using the pinned model bundle."""

import sqlite3

import altair as alt
import pandas as pd
import skops.io
import streamlit as st

from app_pages.education_advisories import render_advisories, render_conditions
from app_pages.education_history import viewer_history
from app_pages.premium_comparison import (
    compare, decision_hero, render_carriers, render_deadline, render_preference, service_text, services_table,
)
from src.education.deadline import METHOD, arrival_window, deadline_note
from src.education.geography import FIPS, resolve_state, states_for
from src.education.prediction import (
    DASHBOARD_WEATHER, SOURCE, SYNTHETIC_NOTICE, evaluate_shipment, option_key, service_name,
)
from src.education.precision_pricing import precise_estimate
from src.education.pricing import PRICE_NOTICE, ZONE_TOOL, option_estimate, price_label
from src.education.tracking import add_tracking
from src.state import get_saved_quotes, get_saved_shipment, shipment_summary
from src.us_simulation.lab import PUBLIC_MANIFEST_DIGEST, load_public_simulation
from src.us_simulation.simulator import LOCATIONS, SERVICE_DAYS, distance_miles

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


def render_prices_without_model(shipment):
    available = [(carrier, service, precise_estimate(shipment, carrier, service))
                 for carrier, service in SERVICE_DAYS]
    available = [item for item in available if item[2]]
    if not available:
        st.caption("No educational price covers these inputs. Try the official carrier calculators.")
        return
    st.subheader("Educational prices")
    st.caption(PRICE_NOTICE)
    for carrier, service, estimate in available:
        st.markdown(f"{service_name(carrier, service)} · {price_label(estimate)} · "
                    f"{estimate['kind']} · [Carrier publication]({estimate['source']})")


def render():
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
        render_prices_without_model(shipment)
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
            render_prices_without_model(shipment)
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
    st.caption(PRICE_NOTICE)
    actions = st.columns(4) if shipment["mode"] == "Business" else st.columns(3)
    actions[0].page_link("app_pages/recommendations.py", label="Ask RouteWise", icon=":material/forum:")
    def open_quotes():
        st.session_state["delivery_section"] = "Carrier quotes"

    actions[1].button("Carrier quotes", on_click=open_quotes, icon=":material/compare_arrows:")
    actions[2].page_link("app_pages/shipment_input.py", label="Edit shipment", icon=":material/edit:")
    if shipment["mode"] == "Business":
        actions[3].page_link("app_pages/business_analytics.py", label="Business overview",
                             icon=":material/monitoring:", help="Spending, carrier usage, actual delivery and tracking")
    render_preference(shipment, "delivery")
    render_deadline(shipment, "delivery")
    selected = render_carriers(result, quotes, ranked, quotes_by_service, winner, "delivery")
    result["selected"] = option_key(selected)
    with st.expander("Compare All Services"):
        st.dataframe(services_table(options, ranked, quotes_by_service, shipment), hide_index=True)
    render_conditions(shipment, result["origin"], result["destination"])
    render_advisories(result["origin"], result["destination"])
    weather, scenario_rows = render_weather_scenarios(selected)
    render_save(result, selected, weather, quotes_by_service)
    with st.expander("How RouteWise Calculates This"):
        st.write(SYNTHETIC_NOTICE)
        if shipment.get("deliver_by"):
            st.write(METHOD)
            st.write("Weather forecasts may end before the requested date. The deadline remains valid.")
        st.write("Prices assume standard rectangular U.S. parcels and drop-off. Confirm carrier eligibility and "
                 "any applicable charges. Personal or Business mode does not establish address type or account rates.")
        st.markdown(f"[Official USPS zone information]({ZONE_TOOL})")
        for option in options:
            estimate = option_estimate(option)
            if estimate:
                st.markdown(f"**{service_text(option)}** · {estimate['kind']} · {price_label(estimate)} · "
                            f"{estimate['bracket']} {estimate['unit']} billable · {estimate['zones']}. "
                            f"{estimate['included']}. {estimate['excluded']}. "
                            f"[Source dated {estimate['revision']}]({estimate['source']})")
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
    requested = shipment.get("deliver_by")
    weather_window = arrival_window(shipment["shipping_date"], chosen["scenarios"][weather]["interval"])
    if requested:
        st.caption(f"Deliver by {requested:%b %d, %Y} · {weather} · "
                   + deadline_note({"window": weather_window}, shipment))
    with st.form("rw_save_decision"):
        st.write(f"**{service_text(chosen)}** · {weather}")
        paid = st.number_input("Actual price paid (USD), if known", min_value=0.0, max_value=100000.0, value=None)
        saved = st.form_submit_button("Save shipment decision", type="primary", icon=":material/bookmark:")
    if saved:
        matched_price = quotes_by_service.get(option_key(chosen), (None, None))[1]
        case = chosen["scenarios"][weather]
        estimate = option_estimate(chosen) or {}
        central = estimate.get("central_cents")
        original_price = ({"amount": matched_price, "basis": "User-entered quote"} if matched_price is not None else
                          {"amount": central / 100, "basis": "Educational price estimate"} if central is not None else None)
        try:
            history = viewer_history()
            identifier = history.save({
                "shipment": shipment | {"shipping_date": shipment["shipping_date"].isoformat(),
                                        "deliver_by": requested.isoformat() if requested else None},
                "modeled_arrival_window": weather_window,
                "original_price_estimate": original_price,
                "original_duration_interval": case["interval"],
                "origin_state": result["origin"], "destination_state": result["destination"],
                "carrier": chosen["carrier"], "service": chosen["service"], "weather": weather,
                "duration": case["days"], "delay_risk": case["delay_risk"],
                "price": paid if paid is not None else matched_price,
                "price_basis": "User-recorded payment" if paid is not None else "User-entered quote",
                "source": SOURCE, "model": PUBLIC_MANIFEST_DIGEST,
            })
            if history.demo:
                add_tracking(history, "DEMOSUMMIT" + identifier.replace("-", "")[:12], chosen["carrier"], identifier)
            st.success("Saved. Open My Shipments to review it.")
        except (ValueError, OSError, sqlite3.Error):
            st.error("Shipment history could not be saved. Try again from this dashboard.")
    st.page_link("app_pages/business_analytics.py", label="Open My Shipments", icon=":material/history:")
