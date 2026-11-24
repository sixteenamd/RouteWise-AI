import streamlit as st

st.set_page_config(page_title="RouteWise AI", page_icon="📦")

navigation = st.navigation(
    [
        st.Page("app_pages/shipment_input.py", title="Shipment Input", default=True),
        st.Page("app_pages/carrier_rates.py", title="Carrier Rate Comparison"),
        st.Page("app_pages/ml_predictions.py", title="ML Cost Predictions"),
        st.Page("app_pages/recommendations.py", title="AI Recommendations"),
        st.Page("app_pages/business_analytics.py", title="Business Analytics"),
    ]
)
navigation.run()
