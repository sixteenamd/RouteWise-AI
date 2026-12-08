"""Customer history, outcome feedback, and interactive evidence summaries."""

import sqlite3
from datetime import date
from statistics import mean

import altair as alt
import pandas as pd
import streamlit as st

from app_pages.education_history import demo_controls, render_history, viewer_history
from app_pages.education_tracking import render_tracking
from app_pages.education_route_map import map_boundaries
from app_pages.industry_research import industry_research
from src.education.analytics import history_facts, history_insights, observed_export, present
from src.education.prediction import service_name
from src.education.tracking import tracking_records


def filter_rows(records, facts):
    if not records:
        return records, facts
    with st.expander("Filter shipment history"):
        dates = [date.fromisoformat(row["shipment"]["shipping_date"]) for row in records]
        first, last = min(dates), max(dates)
        bounds = st.date_input("Shipping dates", (first, last), key="rw_history_dates")
        first_col, second_col = st.columns(2)
        carriers = first_col.multiselect("Carriers", sorted({row["carrier"] for row in records}), key="rw_history_carriers")
        services = second_col.multiselect("Services", sorted({service_name(row["carrier"], row["service"])
                                           for row in records}), key="rw_history_services")
        destinations = first_col.multiselect("Destinations", sorted({row["destination_state"] for row in records}),
                                            key="rw_history_destinations")
        statuses = second_col.multiselect("Recorded status", sorted({fact["stage"] for fact in facts}),
                                          key="rw_history_statuses")
        deadline = first_col.selectbox("Requested deadline outcome", ("Any", "Met", "Missed", "Unknown"),
                                       key="rw_history_deadline")
        upper_weight = second_col.number_input("Maximum weight (lb)", min_value=0.0, value=None, key="rw_history_weight")
    start, finish = (bounds[0], bounds[-1]) if bounds else (first, last)
    selected = [(row, fact) for row, fact in zip(records, facts) if (
        start.isoformat() <= fact["ship_date"] <= finish.isoformat()
        and (not carriers or row["carrier"] in carriers)
        and (not services or service_name(row["carrier"], row["service"]) in services)
        and (not destinations or row["destination_state"] in destinations)
        and (not statuses or fact["stage"] in statuses)
        and (upper_weight is None or row["shipment"]["weight"] <= upper_weight)
        and (deadline == "Any" or fact["customer_on_time"] is {"Met": True, "Missed": False, "Unknown": None}[deadline])
    )]
    return [row for row, _ in selected], [fact for _, fact in selected]


def metric_values(rows):
    paid = present(rows, "paid")
    actual = present(rows, "actual_days")
    deadlines = present(rows, "customer_on_time")
    errors = present(rows, "absolute_error")
    intervals = present(rows, "interval_covered")
    metrics = (
        ("Shipments", len(rows)), ("Completed deliveries", sum(row["completed"] for row in rows)),
        ("Active shipments", sum(row["active"] for row in rows)),
        ("Recorded spend", f"${sum(paid):,.2f}" if paid else "—"),
        ("Avg. paid shipment", f"${mean(paid):,.2f}" if paid else "—"),
        ("Avg. actual transit", f"{mean(actual):.1f} days" if actual else "—"),
        ("Requested deadline success", f"{mean(deadlines):.0%}" if deadlines else "—"),
        ("Delivery prediction MAE", f"{mean(errors):.2f} days" if errors else "—"),
    )
    with st.container(key="rw_primary_metrics"):
        for start in (0, 4):
            for col, (label, value) in zip(st.columns(4), metrics[start:start + 4]):
                col.metric(label, value, border=True)
    st.caption(f"Coverage · {len(paid)} payments · {len(actual)} timestamp pairs · {len(deadlines)} known deadline outcomes.")
    if intervals:
        st.caption(f"Original modeled interval contained {sum(intervals)} of {len(intervals)} recorded transit durations.")
    differences = present(rows, "price_difference")
    if differences:
        st.caption(f"Mean recorded payment less original estimate: ${mean(differences):+.2f} across {len(differences)} paired records.")


def destination_map(frame):
    counts = frame["destination"].value_counts().to_dict()
    features = [feature | {"properties": feature["properties"] | {
        "count": counts.get(feature["properties"]["state"], 0),
    }} for feature in map_boundaries()["features"]]
    return alt.Chart(alt.InlineData(values=features)).mark_geoshape(stroke="#ffffff", strokeWidth=.7).encode(
        color=alt.Color("properties.count:Q", title="Shipments", scale=alt.Scale(scheme="teals")),
        tooltip=[alt.Tooltip("properties.state:N", title="Destination"), alt.Tooltip("properties.count:Q", title="Shipments")],
    ).project(type="albersUsa")


def shipment_trends(rows):
    if not rows:
        st.caption("Trends appear after selecting saved shipments.")
        return
    st.subheader("Shipping performance")
    frame = pd.DataFrame([{key: value for key, value in row.items() if key not in ("id", "acceptance", "delivery")} for row in rows])
    topic = st.radio("Chart group", ("Trends", "Carriers & destinations", "Delivery outcomes"), horizontal=True)
    base = alt.Chart(frame)
    line = base.mark_line(point=True, color="#18776a")
    bar = base.mark_bar(cornerRadiusEnd=5, color="#3067ae")
    if topic == "Trends":
        charts = (
            (line.encode(x="month:O", y=alt.Y("sum(paid):Q", title="Recorded USD"),
                         tooltip=["month:O", alt.Tooltip("sum(paid):Q", format=".2f")]), "Monthly recorded spend", "paid"),
            (line.encode(x="month:O", y=alt.Y("count():Q", title="Shipments"), tooltip=["month:O", "count():Q"]),
             "Monthly shipment volume", None),
        )
    elif topic == "Carriers & destinations":
        charts = (
            (base.mark_arc(innerRadius=49).encode(theta="count():Q", color="carrier:N", tooltip=["carrier:N", "count():Q"]),
             "Carrier utilization", None),
            (bar.encode(x=alt.X("mean(paid):Q", title="Mean recorded USD"), y="carrier:N",
                        tooltip=["carrier:N", alt.Tooltip("mean(paid):Q", format=".2f"), "valid(paid):Q"]),
             "Paid cost by carrier", "paid"),
            (bar.encode(x=alt.X("mean(actual_days):Q", title="Mean recorded days"), y="carrier:N",
                        tooltip=["carrier:N", "mean(actual_days):Q", "valid(actual_days):Q"]),
             "Recorded transit by carrier", "actual_days"),
            (destination_map(frame), "Shipment destinations", None),
        )
    else:
        frame["deadline_outcome"] = frame["customer_on_time"].map({True: "Met", False: "Missed"}).fillna("Unknown")
        charts = (
            (alt.Chart(frame).mark_bar().encode(x=alt.X("count():Q", title="Shipments"), y="month:O",
                                               color="deadline_outcome:N",
                                               tooltip=["month:O", "deadline_outcome:N", "count():Q"]),
             "Requested deadline performance", None),
            (base.mark_circle(size=55).encode(x=alt.X("modeled_days:Q", title="Original modeled days"),
                       y=alt.Y("actual_days:Q", title="Recorded transit days"), color="carrier:N",
                       tooltip=["carrier:N", "modeled_days:Q", "actual_days:Q"]), "Predicted versus recorded", "actual_days"),
            (line.encode(x="month:O", y=alt.Y("mean(absolute_error):Q", title="Mean absolute error (days)"),
                         tooltip=["month:O", "mean(absolute_error):Q", "valid(absolute_error):Q"]),
             "Prediction error over time", "absolute_error"),
        )
    columns = st.columns(2)
    for index, (chart, title, field) in enumerate(charts):
        column = columns[index % 2]
        with column:
            if field is not None and not frame[field].notna().any():
                st.caption(f"{title} · Add recorded evidence to see this chart.")
            else:
                if field:
                    chart = chart.transform_filter(f"isValid(datum.{field})")
                st.altair_chart(chart.properties(height=212, title=title))


st.title("My Shipments")
st.caption("Review spending, delivery performance, and recorded tracking events.")
demo_controls()
if st.session_state.pop("summit_outcome_saved", False):
    st.success("Recorded outcomes updated. Original estimates and predictions were preserved.")
personal, tracking_tab, research = st.tabs(["Overview", "Tracking", "Industry Research"])
store = viewer_history()
try:
    records = store.records()
    with tracking_tab:
        render_tracking(store, records)
    tracking = tracking_records(store)
    with personal:
        shown, facts = filter_rows(records, history_facts(records, tracking))
        metric_values(facts)
        shipment_trends(facts)
        with st.expander("Shipping insights", expanded=bool(facts)):
            for note in history_insights(shown, facts):
                st.write(note)
        render_history(store, tracking=tracking, shown_ids={row["id"] for row in shown})
        if not store.demo and shown:
            with st.expander("Export permissioned delivery observations"):
                allowed = st.checkbox("I have permission to share these parcel observations for model development.")
                export = observed_export(store, shown, facts, permitted=allowed)
                if export:
                    st.download_button(f"Download {len(export)} eligible observations",
                                       pd.DataFrame(export).to_csv(index=False), "permissioned-delivery-observations.csv",
                                       mime="text/csv")
                st.caption("Includes completed timestamp pairs and package attributes. No tracking identifiers, ZIP codes or modeled outcomes.")
except (OSError, ValueError, sqlite3.Error):
    st.error("Private shipment history is unavailable.")
with research:
    industry_research()
