from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st


def industry_research():
    st.subheader("Historical USPS service performance")
    st.caption("National Market Dominant mail products, fiscal years 2019–2020. Published percentages describe the selected mail product during those years. They do not measure current parcel performance.")
    st.write("Compare each observed quarter with its published target. These aggregate figures help "
             "benchmark service reporting. The simulator generates its own parcel outcomes independently.")
    path = Path(__file__).resolve().parents[1] / "references/prc_service_performance.csv"
    data = pd.read_csv(path)
    product = st.selectbox("Mail product", data["product"].unique(), key="industry_mail_product")
    series = data.loc[data["product"].eq(product)].copy()
    series["Fiscal quarter"] = "FY" + series["fiscal_year"].astype(str) + " Q" + series["quarter"].astype(str)
    long = series.melt(id_vars="Fiscal quarter", value_vars=["percent_on_time", "target_percent"],
                       var_name="Measure", value_name="Percent")
    long["Measure"] = long["Measure"].map({"percent_on_time": "Reported on time", "target_percent": "Target"})
    st.altair_chart(alt.Chart(long).mark_line(point=True, invalid="break-paths-show-domains").encode(
        x="Fiscal quarter:O", y=alt.Y("Percent:Q", scale=alt.Scale(domain=[0, 100])),
        color="Measure:N", tooltip=["Fiscal quarter:O", "Measure:N", "Percent:Q"],
    ))
    st.dataframe(series[["Fiscal quarter", "percent_on_time", "target_percent"]].rename(columns={
        "percent_on_time": "Reported on time (%)", "target_percent": "Target (%)",
    }), hide_index=True)
    st.caption("Blank values were reported as missing or had no target. The displayed products do not represent all USPS services.")
    st.markdown("[Source: Postal Regulatory Commission Service Performance Dashboard](https://www.prc.gov/dash-deploy/)")
