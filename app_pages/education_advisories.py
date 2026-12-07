import streamlit as st

from src.education.advisories import USPS_SOURCE, active_items, fetch_alerts, fresh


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
