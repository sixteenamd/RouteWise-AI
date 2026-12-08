import streamlit as st

from app_pages.carrier_rates import render as render_quotes
from app_pages.education_prediction import render as render_education
from app_pages.research_lab import render as render_research
from src.state import get_saved_shipment

st.title("Delivery Dashboard")
sections = ("Shipping decision", "Carrier quotes", "Model Lab & Methodology")
if st.session_state.pop("education_open", False):
    st.session_state["delivery_section"] = sections[0]
section = st.radio("Dashboard section", sections, key="delivery_section", horizontal=True,
                   label_visibility="collapsed")
if section == sections[1]:
    render_quotes(get_saved_shipment())
elif section == sections[2]:
    render_research()
else:
    render_education()
