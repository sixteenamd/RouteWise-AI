from html import escape

import streamlit as st

from app_pages.education_route_map import render_shipment_map

from src.education.advisories import (
    USPS_SOURCE, active_items, daily_destination_forecast, fetch_alerts, fetch_forecast,
    fetch_observation, fresh, shipping_forecast, timestamp, weather_signals,
)
from src.education.geography import states_for
from src.education.public_data import census_points
from src.education.prediction import option_key, service_name


@st.cache_data(ttl=300, max_entries=24, show_spinner=False)
def current_alerts(state):
    return fetch_alerts(state)


def save_usps_note():
    st.session_state["education_usps_note"] = st.session_state.get("education_usps_note_input", "")


def render_advisories(origin, destination):
    with st.expander("Current shipping conditions"):
        st.caption("Statewide alerts may not affect the route or delivery date. The simulation uses the scenario you choose.")
        st.markdown(f"[Official USPS service alerts]({USPS_SOURCE})")
        st.caption("USPS advisories require a manual check. This app does not poll the USPS page.")
        st.session_state.setdefault("education_usps_note_input", st.session_state.get("education_usps_note", ""))
        st.text_area("Optional note from your USPS advisory check", key="education_usps_note_input",
                     max_chars=500, on_change=save_usps_note)
        if not origin or not destination:
            return
        if st.button("Check NOAA / National Weather Service alerts"):
            snapshots, failures = {}, []
            for state in dict.fromkeys((origin, destination)):
                try:
                    snapshots[state] = current_alerts(state)
                except (OSError, ValueError, AttributeError):
                    failures.append(state)
            st.session_state["education_alerts"] = snapshots
            st.session_state["education_alert_failures"] = failures

        for state in dict.fromkeys((origin, destination)):
            snapshots = st.session_state.get("education_alerts", {})
            snapshot = snapshots.get(state)
            if state in st.session_state.get("education_alert_failures", ()):
                st.info(f"NWS alerts were unavailable for {state}.")
            if not fresh(snapshot):
                if snapshot:
                    st.info(f"NWS alerts for {state} are stale. Check again for current conditions.")
                continue
            st.caption(f"{state} · NWS retrieved {snapshot['retrieved']}")
            alerts = active_items(snapshot)
            if not alerts:
                st.write("No active alerts in the latest NWS response for this state.")
            for alert in alerts:
                st.text(f"{alert['event']} · {alert['area']}\nIssued {alert['issued']}\n{alert['description']}")
                st.markdown(f"[Official NWS source]({alert['source']})")


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def current_conditions(endpoints):
    """Fetch each unique endpoint/state once. One failed source keeps the others available."""
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=4) as executor:
        alerts = {state: executor.submit(fetch_alerts, state) for state in {item[0] for item in endpoints}}
        forecasts = {point: executor.submit(fetch_forecast, point) for point in {item[1] for item in endpoints}
                     if point is not None}

        origin_point = endpoints[0][1]
        observations = {origin_point: executor.submit(fetch_observation, origin_point)} if origin_point else {}

        def collect(jobs):
            available = {}
            for key, future in jobs.items():
                try:
                    available[key] = future.result()
                except (OSError, KeyError, ValueError, TypeError, AttributeError):
                    continue
            return available

        reports = collect(forecasts)
        for point, observation in collect(observations).items():
            reports.setdefault(point, {"periods": []})["observation"] = observation
        return collect(alerts), reports


def render_conditions(shipment, origin, destination):
    points = census_points()
    endpoints = tuple((state, tuple(points[postal]) if postal in points and state in states_for(postal) else None)
                      for state, postal in ((origin, shipment["origin_zip"]), (destination, shipment["destination_zip"])))
    render_shipment_map(shipment, endpoints)
    model = st.session_state.get("education_result", {})
    option = next((item for item in model.get("options", ()) if option_key(item) == model.get("selected")), None)
    matches = model.get("shipment") == shipment and (model.get("origin"), model.get("destination")) == (origin, destination)
    arrival_window = option["window"] if matches and option else None
    st.subheader("Weather & Delivery Outlook")
    st.caption("National Weather Service conditions are separate from the modeled weather scenarios.")
    with st.spinner("Checking National Weather Service conditions…"):
        alerts, forecasts = current_conditions(endpoints)

    context = []
    for column, side, (state, point) in zip(st.columns(2), ("Origin", "Destination"), endpoints):
        snapshot = alerts.get(state)
        forecast = forecasts.get(point) or {}
        at_origin = side == "Origin"
        with column.container(border=True, key=f"rw_panel_forecast_{side}"):
            st.markdown(f"**{side} · {state}**")
            if at_origin:
                periods = shipping_forecast(forecast, shipment["shipping_date"])
                show_observation(forecast.get("observation"))
                st.caption(f"Departure forecast · {shipment['shipping_date']:%b %d}")
            else:
                periods = arrival_periods(forecast, arrival_window)
                if arrival_window:
                    st.caption(f"{service_name(*option_key(option))} · Modeled arrival {arrival_window[0]} to {arrival_window[1]}")
            if periods:
                show_forecast(periods, forecast, point, arrival_window if not at_origin else None)
            elif not at_origin and not arrival_window:
                st.info("An arrival window is needed for the destination forecast.")
            elif forecast.get("periods"):
                topic = "shipping date" if at_origin else "estimated arrival window"
                st.info(f"The {topic} is outside the available NWS forecast.")
            else:
                st.info("Endpoint forecast unavailable.")
            advisory = active_items(snapshot) if fresh(snapshot) else []
            if advisory:
                st.caption(f"{len(advisory)} statewide alerts shown in Current shipping conditions.")
            elif fresh(snapshot):
                st.caption("NWS returned no active statewide alerts.")
            else:
                st.caption("Current statewide alerts unavailable.")
        context.append({"side": side, "state": state, "periods": periods,
                        "forecast": forecast if forecast.get("periods") else None, "alert_snapshot": snapshot})
    st.session_state["education_conditions"] = {"shipment": shipment.copy(), "endpoints": context}
    st.session_state["education_alerts"] = alerts


def arrival_periods(forecast, window):
    if not window:
        return []
    first, last = window
    return [period for period in forecast.get("periods", ()) if first <= period["date"] <= last]


def show_observation(observation):
    if not observation:
        st.caption("Recent NWS station observation unavailable.")
        return
    reading = [observation["summary"]]
    if observation["temp"] is not None:
        reading.insert(0, f"{observation['temp']}°F")
    st.write("Latest observation · " + " · ".join(filter(None, reading)))
    st.caption(f"{observation['station']} · {observation['observed']:%b %d, %H:%M %Z}")
    st.markdown(f"[NWS station observation]({observation['source']})")


def show_forecast(periods, forecast, point, arrival_window):
    period = periods[0]
    temperature = (f"{period['temperature']}°{period['unit']}"
                   if period['unit'] and period['temperature'] is not None else "Temperature unknown")
    st.markdown(f'<div class="rw-forecast"><span class="rw-weather-icon" aria-hidden="true">'
                f'{forecast_icon(period["summary"])}</span>'
                f'<div><b>{escape(temperature)}</b><br>{escape(period["summary"])}</div></div>',
                unsafe_allow_html=True)
    st.caption(period_detail(period))
    refreshed = timestamp(forecast["retrieved"]).strftime("%b %d, %H:%M %Z")
    st.caption(f"First available period · {period['date']} · Retrieved {refreshed}")
    lat, lon = point
    public_url = f"https://forecast.weather.gov/MapClick.php?lat={lat:.3f}&lon={lon:.3f}"
    st.markdown(f"[View the full local forecast on weather.gov]({public_url})")
    if arrival_window:
        if periods[0]["date"] > arrival_window[0] or periods[-1]["date"] < arrival_window[-1]:
            st.caption("NWS currently covers only part of the estimated arrival window.")
        for headline, details, notes in daily_destination_forecast(periods):
            with st.expander(headline):
                st.caption(details)
                if notes:
                    st.caption(" · ".join(notes))
                for row in periods:
                    if headline.startswith(row["date"]) and row.get("detail"):
                        st.text(f"{row['period']} · {row['detail']}")
    elif len(periods) > 1:
        with st.expander("More departure forecast periods"):
            for row in periods[1:]:
                st.write(f"{row['period']} · {row['summary']}")
                st.caption(period_detail(row))


def forecast_icon(summary):
    text = summary.casefold()
    if any(word in text for word in ("snow", "blizzard", "flurr")):
        return "❄"
    if any(word in text for word in ("rain", "shower", "storm")):
        return "☂"
    if "wind" in text:
        return "≋"
    if "cloud" in text or "fog" in text:
        return "☁"
    return "☀" if "sun" in text or "clear" in text else "◌"


def period_detail(period):
    precip = period["precip"]
    amount = f"{precip}%" if precip is not None else "unknown"
    return f"Precipitation {amount} · Wind {period['wind'] or 'unknown'}"
