import sqlite3
from html import escape

import streamlit as st
from streamlit.components.v1 import html

from src.education.tracking import (
    ManualTracking, STATUSES, TRACKING_LINKS, add_tracking, append_events, detect_carrier,
    import_events, manual_event, mark_delivered, normalize_number, parse_time, tracking_records,
)


def copy_tracking_number(number):
    # Only validated ASCII letters and digits enter the local iframe. It has no external resources.
    number = normalize_number(number)
    html(f"""
    <style>
      body {{ margin: 0; font: 16px system-ui, sans-serif; color: #172B45; }}
      button {{ padding: .45rem .7rem; font: inherit; color: inherit; background: #FFFFFF;
                border: 1px solid #72849B; border-radius: .5rem; cursor: pointer; }}
      button:focus-visible {{ outline: 2px solid #0F766E; }}
      input {{ box-sizing: border-box; width: 100%; margin-top: .2rem; }}
      [role="status"] {{ display: block; font-size: .8rem; margin-top: .2rem; }}
    </style>
    <button type="button" id="copy">Copy Tracking Number</button>
    <span role="status"></span>
    <input value="{number}" aria-label="Saved tracking number to copy" readonly hidden>
    <script>
      const button = document.getElementById("copy");
      const number = document.querySelector("input");
      const status = document.querySelector('[role="status"]');
      button.addEventListener("click", async () => {{
        try {{
          await navigator.clipboard.writeText(number.value);
          number.hidden = true;
          status.textContent = "Copied.";
        }} catch {{
          number.hidden = false;
          number.select();
          if (document.execCommand("copy")) {{
            number.hidden = true;
            button.focus();
            status.textContent = "Copied.";
          }} else {{
            status.textContent = "Copy the selected number.";
          }}
        }}
      }});
    </script>
    """, height=86)


def render_timeline(events):
    ordered = sorted(events, key=lambda event: parse_time(event["timestamp"]))
    latest = ordered[-1]
    st.markdown(f'Latest recorded status · <span class="rw-status">{escape(latest["status"])}</span>',
                unsafe_allow_html=True)
    steps = "".join(
        f'<li><strong>{escape(event["status"])}</strong>'
        f'<small>{escape(parse_time(event["timestamp"]).strftime("%b %d, %Y · %H:%M UTC"))}'
        f' · {escape(event["source"])}</small></li>' for event in ordered
    )
    st.markdown(f'<div class="rw-timeline"><ol aria-label="Recorded tracking timeline">{steps}</ol></div>',
                unsafe_allow_html=True)


def render_tracking(store, shipments):
    st.subheader("Shipment tracking")
    st.caption("Fictional demo events and identifiers." if store.demo else
               "Tracking identifiers stay in your private history. Open the official carrier site for verified scans.")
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
                st.session_state["active_tracking_id"] = add_tracking(store, number, carrier, shipment_id)
                st.success(f"Tracking number ending {normalize_number(number)[-4:]} saved privately.")
            except (ValueError, OSError, sqlite3.Error):
                st.error("Check the tracking number, chosen carrier and shipment. The number may already be saved.")
    rows = {row["id"]: row for row in tracking_records(store)}
    if not rows:
        st.info("Status unknown. Add a tracking number to organize your recorded updates.", icon=":material/local_shipping:")
        return
    if st.session_state.get("active_tracking_id") not in rows:
        st.session_state["active_tracking_id"] = next(iter(rows))
    active = st.selectbox("Saved tracking number", list(rows), key="active_tracking_id",
                          format_func=lambda key: f"{rows[key]['carrier']} · ending {rows[key]['number'][-4:]}")
    record = rows[active]
    linked = next((row for row in shipments if row["id"] == record["shipment_id"]), None)
    if linked:
        shipment = linked["shipment"]
        st.markdown(f"**{record['carrier']} · {linked['service'].replace('_', ' ').title()}**")
        st.caption(f"Ships {shipment['shipping_date']} · Requested delivery {shipment.get('deliver_by') or 'unspecified'}")
        if linked.get("modeled_arrival_window"):
            st.caption("Original arrival window " + " to ".join(linked["modeled_arrival_window"]))
        if linked["price_basis"] == "User-recorded payment" and linked["price"] is not None:
            st.caption(f"Recorded payment ${linked['price']:.2f}")
    provider = ManualTracking()
    verified = provider.events(record["carrier"], record["number"])
    if store.demo:
        st.caption(f"Fictional identifier · {record['number']}")
    else:
        copy, carrier_page = st.columns(2)
        with copy:
            copy_tracking_number(record["number"])
        carrier_page.link_button("Open official carrier tracking", TRACKING_LINKS[record["carrier"]])
        st.caption("Copy the saved number, then paste it on the carrier’s site.")
        with st.expander("Show private identifier"):
            st.code(record["number"], language=None)
    st.caption("The timeline shows recorded evidence for each stage.")
    timeline = st.container(border=True)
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
    with st.form("confirm_tracking_delivery"):
        delivered_at = st.text_input("Delivery timestamp in destination local time",
                                     value=linked.get("delivery_local_at", "") if linked else "",
                                     key=f"rw_delivered_at_{active}",
                                     help="ISO 8601 with the destination’s UTC offset. This confirms or corrects the reported delivery.")
        if st.form_submit_button("Mark as Delivered"):
            try:
                mark_delivered(store, active, delivered_at.strip())
            except (ValueError, OSError, sqlite3.Error) as error:
                st.error(str(error) if isinstance(error, ValueError) else "Could not save the reported delivery.")
            else:
                updated = True
                st.success("Recorded outcomes updated. Original estimates and predictions were preserved.")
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
    with timeline:
        recorded = {event["status"] for event in events}
        if linked:
            recorded.add("Planned")
        stages = ("Planned", "Accepted", "In transit", "Out for delivery", "Delivered")
        chips = "".join(
            '<li class="' + ("recorded" if stage in recorded else "unknown") + '">' + stage
            + "<small>" + ("Recorded" if stage in recorded else "No evidence") + "</small></li>"
            for stage in stages
        )
        st.markdown(f'<ol class="rw-tracking-stages" aria-label="Shipment lifecycle">{chips}</ol>',
                    unsafe_allow_html=True)
        if events:
            render_timeline(events)
            with st.expander("Recorded event data"):
                st.table(events)
        else:
            st.info("No events recorded. Planned until carrier acceptance is recorded.")
