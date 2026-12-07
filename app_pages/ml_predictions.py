import streamlit as st

from app_pages.education_prediction import render as render_education
from app_pages.routing_research import render as render_routing
from app_pages.us_simulation_lab import render as render_simulation

educational_entry = st.session_state.pop("education_open", False)
if educational_entry:
    st.session_state["research_area"] = "U.S. Delivery Simulation Lab"
research = st.radio(
    "Research area",
    ("U.S. Delivery Prediction", "U.S. Last-Mile Routing", "U.S. Delivery Simulation Lab"),
    horizontal=True,
    key="research_area",
)
if research == "U.S. Last-Mile Routing":
    render_routing()
    st.stop()

if research == "U.S. Delivery Simulation Lab":
    if educational_entry or st.session_state.get("education_mode"):
        if st.button("View historical simulation examples"):
            st.session_state["education_mode"] = False
            st.rerun()
        render_education()
    else:
        render_simulation()
        if st.button("Predict a shipment"):
            st.session_state["education_mode"] = True
            st.rerun()
    st.stop()

st.title("U.S. Delivery Prediction")
st.info("U.S. prediction model not yet available.")
st.write(
    "Training a real parcel delivery model requires permissioned U.S. shipment records with "
    "carrier, service, origin and destination, carrier acceptance time, and actual delivery time. "
    "Estimating delay risk also requires the original shipment deadline and when it was recorded."
)
st.write(
    "Archived NOAA forecasts and weather observations available at acceptance could help "
    "explain disruptions. Any benefit needs to be measured on later shipments."
)
st.caption(
    "U.S. Last-Mile Routing studies historical multi-stop sequences. The U.S. Delivery Simulation "
    "Lab explores synthetic parcels. Neither section estimates real parcel delivery dates."
)
