import streamlit as st

from src.state import get_saved_shipment

st.title("Carrier Rate Comparison")
st.info("Coming Soon. Live carrier quotes aren’t available yet.")

shipment = get_saved_shipment()
if shipment is not None:
    st.subheader("Shipment summary")
    st.table(
        {
            "Field": [
                "Shipping mode", "Origin ZIP code", "Destination ZIP code",
                "Package weight", "Package dimensions (L × W × H)",
                "Shipping date", "Shipping priority",
            ],
            "Value": [
                shipment["mode"],
                shipment["origin_zip"],
                shipment["destination_zip"],
                f"{shipment['weight']:g} lb",
                f"{shipment['length']:g} × {shipment['width']:g} × {shipment['height']:g} in",
                shipment["shipping_date"].isoformat(),
                shipment["priority"],
            ],
        }
    )
