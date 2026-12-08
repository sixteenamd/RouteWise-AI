from pathlib import Path

import streamlit as st

assets = Path(__file__).with_name("assets")
st.set_page_config(page_title="RouteWise AI", page_icon=str(assets / "routewise-mark.png"), layout="wide")
st.logo(str(assets / "routewise-logo.png"), icon_image=str(assets / "routewise-mark.png"), size="large")
st.markdown(f"<style>{(assets / 'premium.css').read_text()}</style>", unsafe_allow_html=True)

navigation = st.navigation(
    [
        st.Page("app_pages/shipment_input.py", title="Shipment Planner", default=True),
        st.Page("app_pages/carrier_rates.py", title="Carrier Comparison"),
        st.Page("app_pages/ml_predictions.py", title="ML Predictions"),
        st.Page("app_pages/recommendations.py", title="Ask RouteWise"),
        st.Page("app_pages/business_analytics.py", title="My Shipments"),
    ]
)
navigation.run()
