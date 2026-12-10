"""Historical research views linked from the Delivery Dashboard."""
import streamlit as st

from app_pages.industry_research import industry_research
from app_pages.prediction_workflow import render as render_workflow
from app_pages.routing_research import render as render_routing
from app_pages.us_simulation_lab import render as render_simulation
from src.education.prediction_workflow import WORKFLOW_TAB


def render():
    areas = {
        WORKFLOW_TAB: render_workflow,
        "U.S. Last-Mile Routing": render_routing,
        "U.S. Delivery Simulation Lab": render_simulation,
        "Historical Industry Research": industry_research,
    }
    if "research_area" in st.session_state and st.session_state["research_area"] not in areas:
        del st.session_state["research_area"]
    area = st.radio("Research area", areas, horizontal=True, key="research_area")
    areas[area]()
