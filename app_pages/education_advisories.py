from html import escape

import streamlit as st

from src.education.advisories import (
    USPS_SOURCE, active_items, fetch_alerts, fetch_forecast, fresh, shipping_forecast, timestamp, weather_signals,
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

        def collect(jobs):
            available = {}
            for key, future in jobs.items():
                try:
                    available[key] = future.result()
                except (OSError, KeyError, ValueError, TypeError, AttributeError):
                    continue
            return available

        return collect(alerts), collect(forecasts)


def render_conditions(shipment, origin, destination):
    points = census_points()
    endpoints = tuple((state, tuple(points[postal]) if postal in points and state in states_for(postal) else None)
                      for state, postal in ((origin, shipment["origin_zip"]), (destination, shipment["destination_zip"])))
    with st.spinner("Checking National Weather Service conditions…"):
        alerts, forecasts = current_conditions(endpoints)
    date = shipment["shipping_date"]
    st.subheader("Weather & Delivery Outlook")
    st.caption("Live National Weather Service endpoint forecasts are separate from the modeled scenarios.")
    context = []
    for column, side, (state, point) in zip(st.columns(2), ("Origin", "Destination"), endpoints):
        snapshot = alerts.get(state)
        forecast = forecasts.get(point)
        periods = shipping_forecast(forecast, date)
        advisory = active_items(snapshot) if snapshot else []
        with column.container(border=True, key=f"rw_panel_forecast_{side}"):
            st.markdown(f"**{side} · {state}**")
            if periods:
                period = periods[0]
                icon = forecast_icon(period["summary"])
                temperature = (f"{period['temperature']}°{period['unit']}"
                               if period['unit'] and period['temperature'] is not None else "Temperature unknown")
                st.markdown(f'<div class="rw-forecast"><span class="rw-weather-icon" aria-hidden="true">{icon}</span>'
                            f'<div><b>{escape(temperature)}</b><br>{escape(period["summary"])}</div></div>',
                            unsafe_allow_html=True)
                st.caption(period_detail(period))
                signals = weather_signals(period)
                if signals:
                    st.caption(" · ".join(signals))
                refreshed = timestamp(forecast['retrieved']).strftime('%b %d, %H:%M %Z')
                st.markdown(f"Forecast for {date:%b %d} · Updated {refreshed} · [NWS]({forecast['source']})")
                if len(periods) > 1:
                    with st.expander("More forecast periods"):
                        for extra in periods[1:]:
                            st.write(f"{extra['period']} · {extra['summary']}")
                            st.caption(period_detail(extra))
            elif forecast:
                st.info("The shipping date is outside the forecast range. See the simulated scenarios below.")
            else:
                st.info("Endpoint forecast unavailable.")
            if advisory:
                st.caption(f"{len(advisory)} statewide alerts shown in Current shipping conditions.")
            elif snapshot:
                st.caption("NWS returned no active statewide alerts.")
            else:
                st.caption("Statewide alerts unavailable.")
        context.append({"side": side, "state": state, "periods": periods, "forecast": forecast,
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


def period_detail(period):
    precip = period["precip"]
    amount = f"{precip}%" if precip is not None else "unknown"
    return f"Precipitation {amount} · Wind {period['wind'] or 'unknown'}"
