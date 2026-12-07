import sqlite3

import streamlit as st

from src.education.tracking import (
    ManualTracking, STATUSES, TRACKING_LINKS, add_tracking, append_events, detect_carrier,
    import_events, manual_event, tracking_records,
)


def render_tracking(store, shipments):
    st.subheader("Shipment tracking")
    st.caption("Tracking identifiers stay in your private history. Open the official carrier site for verified scans.")
    with st.expander("Add Tracking Number"):
        number = st.text_input("Tracking number", max_chars=50)
        carriers = list(TRACKING_LINKS)
        suggested = detect_carrier(number)
        carrier = st.selectbox("Confirm carrier", carriers,
                               index=carriers.index(suggested) if suggested else None)
        labels = {row["id"]: f"{row['shipment']['shipping_date']} · {row['shipment']['destination_zip']}"
                  for row in shipments}
        shipment_id = st.selectbox("Link to saved shipment (optional)", [None, *labels],
                                   format_func=lambda key: labels.get(key, "Standalone tracking"))
        if st.button("Save tracking number"):
            try:
                add_tracking(store, number, carrier, shipment_id)
                st.success("Tracking number saved privately.")
            except (ValueError, OSError, sqlite3.Error):
                st.error("Check the tracking number, chosen carrier and shipment. The number may already be saved.")
    rows = tracking_records(store)
    if not rows:
        st.info("No saved tracking numbers.")
        return
    record = st.selectbox("Saved tracking number", rows,
                          format_func=lambda item: f"{item['carrier']} · ending {item['number'][-4:]}")
    provider = ManualTracking()
    verified = provider.events(record["carrier"], record["number"])
    st.link_button("Open official carrier tracking", TRACKING_LINKS[record["carrier"]])
    st.caption("Automatic carrier scans are unavailable. Enter events you recorded or saw at the carrier.")
    with st.expander("Show private identifier"):
        st.code(record["number"], language=None)
    updated = False
    with st.form("save_tracking_event"):
        timestamp = st.text_input("Event timestamp (ISO with time zone)", placeholder="2026-12-01T15:15:00Z")
        status = st.selectbox("Event status", STATUSES)
        if st.form_submit_button("Record event"):
            try:
                append_events(store, record["id"], [manual_event(timestamp, status)])
                updated = True
                st.success("Tracking event recorded.")
            except (ValueError, OSError, sqlite3.Error):
                st.error("Enter a valid event timestamp with a time zone and a supported status.")
    with st.expander("Import reported tracking events"):
        with st.form("import_tracking_events"):
            pasted = st.text_area("Paste timestamp,status rows", placeholder="2026-12-01T15:15:00Z,Accepted",
                                  max_chars=10000)
            if st.form_submit_button("Import events"):
                try:
                    append_events(store, record["id"], import_events(pasted))
                    updated = True
                    st.success("Tracking events imported.")
                except (ValueError, OSError, sqlite3.Error):
                    st.error("Use one valid timestamp and supported status per line.")
    if updated:
        record = next(row for row in tracking_records(store) if row["id"] == record["id"])
    events = (*verified, *record["events"])
    if events:
        st.table(events)
    else:
        st.info("No events recorded. Status is unknown.")
