import sqlite3
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from app_pages.education_history import render_history, viewer_history
from app_pages.education_tracking import render_tracking
from src.education.analytics import shipment_facts
from src.education.tracking import tracking_records


def industry_research():
    st.subheader("Historical USPS service performance")
    st.caption("National Market Dominant mail products, fiscal years 2019–2020. Published percentages describe the selected mail product during those years. They do not measure current parcel performance.")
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


def mean(values):
    return sum(values) / len(values) if values else None


def metric_values(rows):
    paid = [row["paid"] for row in rows if row["paid"] is not None]
    actual = [row["actual_days"] for row in rows if row["actual_days"] is not None]
    promised = [row["on_time"] for row in rows if row["on_time"] is not None]
    metrics = (
        ("Shipments", len(rows)), ("Completed deliveries", sum(row["completed"] for row in rows)),
        ("Avg. actual transit", f"{mean(actual):.1f} days" if actual else "—"),
        ("On time vs. recorded promises", f"{mean(promised):.0%}" if promised else "—"),
        ("Recorded spend", f"${sum(paid):,.2f}" if paid else "—"),
        ("Avg. paid shipment", f"${mean(paid):,.2f}" if paid else "—"),
    )
    for start in (0, 3):
        for col, (label, value) in zip(st.columns(3), metrics[start:start + 3]):
            col.metric(label, value, border=True)
    st.caption(f"Coverage · {len(actual)} with timestamped transit · {len(promised)} with comparable promises "
               f"· {len(paid)} with actual payments. Quote prices are excluded from spend.")


def shipment_trends(rows):
    if not rows:
        st.caption("Trends appear after you save a shipping decision.")
        return
    st.subheader("Shipment trends")
    frame = pd.DataFrame(rows)
    names = ("Carrier usage", "Monthly volume", "Recorded spend", "Actual vs. modeled")
    focus = st.selectbox("Show trend", names, key="rw_shipments_trend")
    if focus == "Carrier usage":
        chart = alt.Chart(frame).mark_bar(cornerRadiusEnd=5, color="#18776a").encode(
            y=alt.Y("carrier:N", title=None, sort="-x"), x=alt.X("count():Q", title="Saved shipments",
                                                               axis=alt.Axis(tickMinStep=1)),
            tooltip=["carrier:N", "count():Q"],
        )
    elif focus == "Monthly volume":
        chart = alt.Chart(frame).mark_line(point=True, color="#3067ae").encode(
            x=alt.X("month:O", title="Shipping month"), y=alt.Y("count():Q", title="Shipments",
                                                               axis=alt.Axis(tickMinStep=1)),
            tooltip=["month:O", "count():Q"],
        )
    elif focus == "Recorded spend":
        if frame["paid"].notna().sum() == 0:
            st.info("Add an actual payment in Shipment details to see recorded spend.")
            return
        chart = alt.Chart(frame.dropna(subset=["paid"])).mark_bar(color="#18776a").encode(
            x=alt.X("month:O", title="Shipping month"), y=alt.Y("sum(paid):Q", title="Recorded USD"),
            tooltip=["month:O", alt.Tooltip("sum(paid):Q", format=".2f")],
        )
    else:
        if frame["actual_days"].notna().sum() == 0:
            st.info("Record acceptance and delivery to compare actual transit against the simulation.")
            return
        chart = alt.Chart(frame.dropna(subset=["actual_days"])).mark_point(filled=True, size=68).encode(
            x=alt.X("modeled_days:Q", title="Synthetic modeled days"),
            y=alt.Y("actual_days:Q", title="Recorded transit days"),
            color="carrier:N", tooltip=["carrier:N", "actual_days:Q", "modeled_days:Q"],
        )
    st.altair_chart(chart.properties(height=230, title=focus).interactive())


st.title("My Shipments")
st.caption("Manage saved decisions, record what happened, and review shipping performance.")
personal, tracking_tab, research = st.tabs(["Overview", "Tracking", "Industry Research"])
store = viewer_history()
try:
    records = store.records()
    with tracking_tab:
        render_tracking(store, records)
    tracking = tracking_records(store)
    with personal:
        carriers = sorted({row["carrier"] for row in records})
        selected = st.selectbox("Filter by carrier", [None, *carriers],
                                format_func=lambda carrier: carrier or "All carriers")
        shown = [row for row in records if not selected or row["carrier"] == selected]
        facts = [shipment_facts(row, tracking) for row in shown]
        metric_values(facts)
        history, trends = st.columns([3, 2])
        with history:
            render_history(store, selected, tracking)
        with trends.container(border=True, key="rw_panel_trends"):
            shipment_trends(facts)
except (OSError, ValueError, sqlite3.Error):
    st.error("Private shipment history is unavailable.")
with research:
    industry_research()
