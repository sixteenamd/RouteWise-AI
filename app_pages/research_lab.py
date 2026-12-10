"""Historical research views linked from the Delivery Dashboard."""
import streamlit as st

from app_pages.industry_research import industry_research
from app_pages.prediction_workflow import render as render_workflow
from app_pages.routing_research import render as render_routing
from app_pages.us_simulation_lab import render as render_simulation


def render():
    areas = ("U.S. Delivery Prediction", "U.S. Last-Mile Routing",
             "U.S. Delivery Simulation Lab", "Historical Industry Research", "Prediction Workflow")
    area = st.radio("Research area", areas, horizontal=True, key="research_area")
    if area == "Prediction Workflow":
        render_workflow()
        return
    if area == areas[1]:
        render_routing()
        return
    if area == areas[2]:
        render_simulation()
        return
    if area == areas[3]:
        industry_research()
        return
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
