import streamlit as st

from app_pages.carrier_rates import render as render_quotes
from app_pages.education_prediction import render as render_education
from src.state import get_saved_shipment

st.title("Delivery Dashboard")
sections = ("Shipping decision", "Carrier quotes")
st.session_state.pop("research_area", None)
if st.session_state.pop("education_open", False) or st.session_state.get("delivery_section", sections[0]) not in sections:
    st.session_state["delivery_section"] = sections[0]
section = st.radio("Dashboard section", sections, key="delivery_section", horizontal=True,
                   label_visibility="collapsed")
if section == sections[1]:
    render_quotes(get_saved_shipment())
else:
    render_education()
