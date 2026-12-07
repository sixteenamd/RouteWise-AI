"""History widgets and authenticated storage selection."""

import hashlib
import os
import sqlite3
from datetime import date
from pathlib import Path
from uuid import uuid4

import streamlit as st
from streamlit.errors import StreamlitAuthError

from src.education.history import History, search
from src.education.prediction import service_name
from src.state import save_shipment


def viewer_history():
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


def render_history(store, carrier=None):
    with st.expander("Shipment history"):
        if store.memory is not None:
            st.caption("History stays in this browser session. Export it before leaving.")
            if os.environ.get("ROUTEWISE_HISTORY_DB") and st.button("Sign in for persistent history"):
                try:
                    st.login()
                except StreamlitAuthError:
                    st.error("Persistent history sign-in is not configured. Session history is still available.")
        else:
            st.caption("History is private to your signed-in account.")
        try:
            records = store.records()
            if records:
                st.download_button("Export my shipment history", store.export_json(), "routewise-history.json",
                                   mime="application/json")
            upload = st.file_uploader("Import a RouteWise export", type=["json"])
            if upload and st.button("Import my shipment history"):
                store.import_json(upload.getvalue())
                st.success("Import complete. Existing shipment IDs were preserved.")
                records = store.records()
            if not records:
                st.info("No saved shipments.")
                st.caption("Demo history · illustration only")
                st.table([{"Destination": "Colorado", "Package": "2 lb · 14 × 10 × 8 in",
                           "Price": "Unknown", "Delivery": "No outcome recorded"}])
                return
            query = st.text_input("Search by ZIP, state code, carrier or date")
            matches = search([row for row in records if not carrier or row["carrier"] == carrier], query)
            if not matches:
                st.info("No matching shipments.")
                return
            row = st.selectbox("Saved shipment", matches, format_func=lambda saved: (
                f"{saved['shipment']['shipping_date']} · {saved['shipment']['origin_zip']} → "
                f"{saved['shipment']['destination_zip']} · {service_name(saved['carrier'], saved['service'])}"
            ))
            if row["price"] is not None:
                st.write(f"{row['price_basis']} · ${row['price']:.2f}")
            st.write(f"Synthetic result · {row['duration']:.1f} days · {row['delay_risk']:.0%} deadline-miss probability")
            actual = st.date_input("Actual delivery date, if known", value=(
                date.fromisoformat(row["actual_delivery"]) if row["actual_delivery"] else None
            ), key=f"education_outcome_{row['id']}")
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
                    if price is not None:
                        values.update(price=price, price_basis="User-recorded payment")
                    store.save(row | values)
                    st.success("Saved your reported outcomes.")
            if st.button("Reuse this shipment"):
                shipment = row["shipment"]
                old_day = date.fromisoformat(shipment["shipping_date"])
                save_shipment(shipment | {"shipping_date": max(old_day, date.today())})
                st.session_state["education_defaults"] = {
                    "origin": row["origin_state"], "destination": row["destination_state"],
                    "service": (row["carrier"], row["service"]), "weather": row["weather"],
                }
                for key in ("education_origin", "education_destination", "education_service", "education_weather"):
                    # The values are read next time the predictor is opened.
                    st.session_state.pop(key, None)
                st.session_state["education_mode"] = True
                st.session_state["education_open"] = True
                st.switch_page("app_pages/shipment_input.py")
        except (OSError, ValueError, sqlite3.Error):
            st.error("Shipment history is unavailable or the import was invalid.")
