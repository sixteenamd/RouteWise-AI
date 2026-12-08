from html import escape

import streamlit as st

from src.education.advisories import (
    USPS_SOURCE, active_items, daily_destination_forecast, fetch_alerts, fetch_forecast, fetch_observation, fresh,
    shipping_forecast, timestamp, weather_signals,
)
from src.education.geography import states_for
from src.education.public_data import census_points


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


def render_conditions(shipment, origin, destination, arrival_window=None):
    points = census_points()
    endpoints = tuple((state, tuple(points[postal]) if postal in points and state in states_for(postal) else None)
                      for state, postal in ((origin, shipment["origin_zip"]), (destination, shipment["destination_zip"])))
    with st.spinner("Checking National Weather Service conditions…"):
        alerts, forecasts = current_conditions(endpoints)
    ship_day = shipment["shipping_date"]
    st.subheader("Departure weather and arrival forecast")
    st.caption("National Weather Service forecasts cover each ZIP area. Statewide alerts are active now "
               "and may expire before the shipment travels.")
    context = []
    for column, side, (state, point) in zip(st.columns(2), ("Origin", "Destination"), endpoints):
        snapshot = alerts.get(state)
        forecast = forecasts.get(point)
        at_origin = side == "Origin"
        periods = shipping_forecast(forecast, ship_day) if at_origin else []
        heading = "Origin weather" if at_origin else "Destination arrival forecast"
        arrival_dates = ""
        if not at_origin and arrival_window:
            first, last = arrival_window
            arrival_dates = first if first == last else f"{first} to {last}"
            periods = [p for p in (forecast or {}).get("periods", []) if first <= p["date"] <= last]
        advisory = active_items(snapshot) if snapshot else []
        with column.container(border=True, key=f"rw_panel_forecast_{side}"):
            st.markdown(f"**{heading} · {state}**")
            if arrival_dates:
                st.caption(f"Estimated arrival window · {arrival_dates}")
            observation = (forecast or {}).get("observation")
            if at_origin and observation:
                reading = []
                if observation["temp"] is not None:
                    reading.append(f"{observation['temp']}°F")
                if observation["summary"]:
                    reading.append(observation["summary"])
                icon = forecast_icon(observation["summary"])
                st.markdown(f'<div class="rw-forecast"><span class="rw-weather-icon" aria-hidden="true">{icon}</span>'
                            f'<div>Latest observation · {escape(" · ".join(reading))}</div></div>', unsafe_allow_html=True)
                observed = observation["observed"]
                st.caption(f"{observation['station']} · {observed:%b %d, %H:%M %Z}")
            elif at_origin:
                st.caption("Station observation unavailable.")
            if periods:
                if not at_origin:
                    for headline, details, notes in daily_destination_forecast(periods):
                        with st.expander(headline, expanded=False):
                            st.caption(details)
                            if notes:
                                st.caption(" · ".join(notes))
                else:
                    for period in periods:
                        with st.expander(f"{period['date']} · {period['period']} · {period['summary']}", expanded=False):
                            precip = period["precip"]
                            st.caption(f"Precipitation {precip if precip is not None else 'unknown'}"
                                       f"{'%' if precip is not None else ''} · "
                                       f"{period['temperature'] if period['temperature'] is not None else 'Temperature unknown'}"
                                       f"{'°' + period['unit'] if period['unit'] and period['temperature'] is not None else ''}"
                                       f" · Wind {period['wind'] or 'unknown'}")
                            signals = weather_signals(period)
                            if signals:
                                st.caption(" · ".join(signals))
                if at_origin:
                    st.caption(f"Departure forecast for {ship_day}")
                elif periods[0]["date"] > first or periods[-1]["date"] < last:
                    st.caption("NWS currently covers only part of the estimated arrival window.")
                refreshed = timestamp(forecast["retrieved"]).strftime("%b %d, %H:%M %Z")
                st.caption(f"NWS forecast updated {refreshed}")
                lat, lon = point
                public_url = f"https://forecast.weather.gov/MapClick.php?lat={lat:.3f}&lon={lon:.3f}"
                st.markdown(f"[View the full local forecast on weather.gov]({public_url})")
            elif not at_origin and not arrival_window:
                st.info("An estimated arrival window is needed for the destination forecast.")
            elif not at_origin and forecast and forecast.get("periods"):
                st.info("The estimated arrival window is outside the available NWS forecast.")
            elif forecast and forecast.get("periods"):
                st.info("The shipping date is outside the available forecast. Historical seasonality remains in the simulation.")
            else:
                st.info("Endpoint forecast unavailable.")
            if advisory:
                st.caption(f"{len(advisory)} statewide alerts shown in Current shipping conditions.")
            elif snapshot:
                st.caption("NWS returned no active statewide alerts.")
            else:
                st.caption("Statewide alerts unavailable.")
        context.append({"side": side, "state": state, "periods": periods,
                        "forecast": forecast if forecast and forecast.get("periods") else None,
                        "alert_snapshot": snapshot})
    st.session_state["education_conditions"] = {"shipment": shipment.copy(), "endpoints": context}
    st.session_state["education_alerts"] = alerts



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
