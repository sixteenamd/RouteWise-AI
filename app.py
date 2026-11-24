import streamlit as st

st.set_page_config(page_title="Shipment intake | RouteWise AI", page_icon="📦")
st.title("Shipment intake")

with st.form("shipment"):
    origin = st.text_input("Origin", placeholder="City, state or postal code")
    destination = st.text_input("Destination", placeholder="City, state or postal code")
    weight = st.number_input(
        "Shipment weight (kg)", min_value=0.0, value=None, step=0.1
    )
    submitted = st.form_submit_button("Submit shipment", type="primary")

if submitted:
    origin = origin.strip()
    destination = destination.strip()

    if not origin or not destination:
        st.error("Enter both an origin and a destination.")
    if weight is None or weight <= 0:
        st.error("Enter a shipment weight greater than zero.")
    if origin and destination and weight is not None and weight > 0:
        st.success("Shipment details accepted.")
        st.table(
            {
                "Field": ["Origin", "Destination", "Shipment weight (kg)"],
                "Value": [origin, destination, str(weight)],
            }
        )
