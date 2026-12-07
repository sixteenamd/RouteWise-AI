import streamlit as st

st.set_page_config(page_title="RouteWise AI", page_icon="📦", layout="wide")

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
