from pathlib import Path

import streamlit as st

assets = Path(__file__).with_name("assets")
st.set_page_config(page_title="RouteWise AI", page_icon=str(assets / "routewise-mark.png"), layout="wide")
st.logo(str(assets / "routewise-logo.png"), icon_image=str(assets / "routewise-mark.png"), size="large")
st.markdown(f"<style>{(assets / 'premium.css').read_text()}</style>", unsafe_allow_html=True)

navigation = st.navigation(
    [
        st.Page("app_pages/shipment_input.py", title="Shipment Planner", default=True),
        st.Page("app_pages/ml_predictions.py", title="Delivery Dashboard"),
        st.Page("app_pages/business_analytics.py", title="My Shipments"),
        st.Page("app_pages/recommendations.py", title="Ask RouteWise"),
        st.Page("app_pages/machine_learning_lab.py", title="Machine Learning Lab"),
    ]
)
if "summit_history" in st.session_state:
    st.sidebar.caption("Demo Mode · Summit Goods Co.")
navigation.run()
