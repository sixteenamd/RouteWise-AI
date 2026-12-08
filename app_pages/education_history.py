"""History widgets and authenticated storage selection."""

import hashlib
import os
import sqlite3
from datetime import date
from html import escape
from pathlib import Path
from uuid import uuid4

import streamlit as st
from streamlit.errors import StreamlitAuthError

from src.education.demo_history import PROFILE, change_demo
from src.education.deadline import assess_deadline, observed_deadline_status
from src.education.history import History, search
from src.education.prediction import service_name
from src.education.tracking import parse_time
from src.state import save_shipment


def viewer_history():
    if "summit_history" in st.session_state:
        return st.session_state["summit_history"]
    path = os.environ.get("ROUTEWISE_HISTORY_DB")
    identity = None
    if path and st.user.is_logged_in and st.user.get("sub") and st.user.get("iss"):
        claims = f"{st.user['iss']}\n{st.user['sub']}"
        identity = hashlib.sha256(claims.encode()).hexdigest()
    if identity:
        return History(identity, Path(path).expanduser())
    if "education_ephemeral_history" not in st.session_state:
        st.session_state["education_ephemeral_history"] = History(str(uuid4()))
    return st.session_state["education_ephemeral_history"]


def demo_controls():
    demo = "summit_history" in st.session_state
    if demo:
        st.info(f"Demo Mode · {PROFILE}. All records and outcomes here are fictional.")
        actions = st.columns(2)
        actions[0].button("Reset Demo History", on_click=change_demo,
                          args=(st.session_state, "reset", str(uuid4())))
        actions[1].button("Exit Demo Mode", on_click=change_demo,
                          args=(st.session_state, "exit", ""))
    else:
        with st.expander("Demo Mode"):
            st.caption(f"Load six months of fictional shipping history for {PROFILE} in a separate session profile.")
            st.button("Load Demo History", on_click=change_demo, args=(st.session_state, "load", str(uuid4())))


def recorded_status(row, tracking):
    matching = [event for item in tracking if item["shipment_id"] == row["id"] and item["carrier"] == row["carrier"]
                for event in item["events"]]
    if matching:
        latest = max(matching, key=lambda event: parse_time(event["timestamp"]))
        return latest["status"], latest["source"]
    return ("Delivered", "User-reported date") if row["actual_delivery"] else ("Status unknown", "")


def render_history_transfer(store, records):
    with st.expander("Import, export & account history"):
        if store.memory is not None:
            st.caption("History stays in this browser session. Export it before leaving.")
            if os.environ.get("ROUTEWISE_HISTORY_DB") and st.button("Sign in for persistent history"):
                try:
                    st.login()
                except StreamlitAuthError:
                    st.error("Persistent history sign-in is not configured. Session history is still available.")
        else:
            st.caption("History is private to your signed-in account.")
        if records:
            st.download_button("Export my shipment history", store.export_json(), "routewise-history.json",
                               mime="application/json")
        upload = st.file_uploader("Import a RouteWise export", type=["json"])
        if upload and st.button("Import my shipment history"):
            store.import_json(upload.getvalue())
            st.success("Import complete. Existing shipment IDs were preserved.")


def render_history(store, carrier=None, tracking=(), shown_ids=None):
    st.subheader("Shipment history")
    try:
        records = store.records()
        if not store.demo:
            render_history_transfer(store, records)
            records = store.records()
        if not records:
            st.info("No saved shipments yet.", icon=":material/inventory_2:")
            st.page_link("app_pages/shipment_input.py", label="Plan a shipment")
            return
        query = st.text_input("Search by ZIP, state code, carrier or date", icon=":material/search:")
        matches = search([row for row in records if (not carrier or row["carrier"] == carrier)
                          and (shown_ids is None or row["id"] in shown_ids)], query)
        if not matches:
            st.info("No matching shipments. Try another search or carrier filter.")
            return
        with st.container(border=True):
            for row in matches[:6]:
                status, evidence = recorded_status(row, tracking)
                service = service_name(row["carrier"], row["service"])
                shipment = row["shipment"]
                cost = (f"${row['price']:.2f}<small>{escape(row['price_basis'])}</small>" if row["price"] is not None
                        else "—<small>No recorded cost</small>")
                tone = "unknown" if not evidence else ""
                st.markdown(
                    f'<div class="rw-history"><span><strong>{escape(shipment["origin_zip"])} → '
                    f'{escape(shipment["destination_zip"])}</strong><small>{escape(service)} · '
                    f'{escape(shipment["shipping_date"])}</small></span>'
                    f'<span><span class="rw-status {tone}">{escape(status)}</span>'
                    f'<small>{escape(evidence)}</small></span><span>{cost}</span></div>',
                    unsafe_allow_html=True,
                )
            if len(matches) > 6:
                st.caption(f"Showing six of {len(matches)}. All matches are available under Shipment details.")
        with st.expander("Shipment details"):
            row = st.selectbox("Saved shipment", matches, format_func=lambda saved: (
                f"{saved['shipment']['shipping_date']} · {saved['shipment']['origin_zip']} → "
                f"{saved['shipment']['destination_zip']} · {service_name(saved['carrier'], saved['service'])}"
            ))
            estimate = row.get("original_price_estimate")
            if estimate:
                st.write(f"Original estimate · ${estimate['amount']:.2f} · {estimate['basis']}")
            if row.get("modeled_arrival_window"):
                st.caption("Original modeled arrival · " + " to ".join(row["modeled_arrival_window"]))
            if row["price"] is not None:
                st.write(f"{row['price_basis']} · ${row['price']:.2f}")
            st.write(f"Synthetic result · {row['duration']:.1f} days · {row['delay_risk']:.0%} deadline-miss probability")
            requested = row["shipment"].get("deliver_by")
            if requested:
                label, _ = assess_deadline(row.get("modeled_arrival_window"), date.fromisoformat(requested))
                status = observed_deadline_status(row["shipment"], row["actual_delivery"])
                st.write(f"Requested delivery by {requested} · {label} at the time of the decision.")
                st.caption(f"Recorded deadline outcome: {status}.")
            actual = st.date_input("Actual delivery date, if known", value=(
                date.fromisoformat(row["actual_delivery"]) if row["actual_delivery"] else None
            ), key=f"education_outcome_{row['id']}",
                help="Enter the date at the destination, using its local calendar.")
            promise = st.text_input(
                "Original promised delivery timestamp",
                value=row.get("commitment_at") or "", key=f"education_promise_{row['id']}",
                help="Optional. Use ISO format with Z or a UTC offset. Enter the original carrier promise only.",
            )
            price = st.number_input("Actual price paid (USD)", min_value=0.0, max_value=100000.0,
                                    value=row["price"] if row["price_basis"] == "User-recorded payment" else None,
                                    key=f"education_payment_{row['id']}")
            if st.button("Save reported outcomes"):
                if actual and (actual > date.today() or actual.isoformat() < row["shipment"]["shipping_date"]):
                    st.error("Choose a delivery date between shipment and today.")
                else:
                    values = {"actual_delivery": actual.isoformat() if actual else None,
                              "commitment_at": promise.strip() or None}
                    if values["actual_delivery"] != row["actual_delivery"]:
                        values["delivery_local_at"] = None
                    if price is not None:
                        values.update(price=price, price_basis="User-recorded payment")
                    store.save(row | values)
                    st.session_state["summit_outcome_saved"] = True
                    st.rerun()
            if st.button("Reuse this shipment"):
                shipment = row["shipment"]
                old_day = date.fromisoformat(shipment["shipping_date"])
                shipping_day = max(old_day, date.today())
                wanted = date.fromisoformat(requested) if requested else None
                save_shipment(shipment | {"shipping_date": shipping_day,
                                          "deliver_by": wanted if wanted and wanted >= shipping_day else None})
                st.session_state["education_defaults"] = {
                    "origin": row["origin_state"], "destination": row["destination_state"],
                    "service": (row["carrier"], row["service"]), "weather": row["weather"],
                }
                for key in ("education_origin", "education_destination", "education_service", "education_weather"):
                    # The values are read next time the predictor is opened.
                    st.session_state.pop(key, None)
                st.session_state["education_open"] = True
                st.switch_page("app_pages/shipment_input.py")
    except (OSError, ValueError, sqlite3.Error):
        st.error("Shipment history is unavailable or the import was invalid.")
