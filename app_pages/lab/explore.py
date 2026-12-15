"""Read-only exploration of an approved sample and a separate cleaning exercise."""
import altair as alt
import pandas as pd
import streamlit as st

from src.ml_lab.data import FIELDS, clean_cases, evidence

TEAL = "#08766b"
GROUPS = ["carrier", "service", "weather_scenario", "origin_region", "destination_region", "simulation_year"]
NUMBERS = ["duration_days", "weight_oz", "length_in", "width_in", "height_in", "deadline_missed", "holiday_pressure"]


def sample():
    data = evidence("sample.csv")
    with st.expander("Filter the sample"):
        columns = st.columns(3)
        for i, name in enumerate(GROUPS):
            options = sorted(data[name].unique().tolist())
            value = columns[i % 3].selectbox(name.replace("_", " ").title(), ["All", *options],
                                             key=f"lab_filter_{name}")
            if value != "All":
                data = data[data[name] == value]
    st.caption(f"Academic v2 · {len(data)} matching rows of 800 systematically sampled from 120,000 generated "
               "shipments. Twenty selected columns. The simulator determines these relationships.")
    if data.empty:
        st.info("Widen the filters to inspect an observation.")
    return data


def explorer():
    with st.expander("Compare the sources"):
        st.write("**16,000 public-profile scenarios** supplied the active training and evaluation cohorts. "
                 "The **120,000 academic scenarios** have a different seed and later pricing references. "
                 "A separate refit used that larger configuration. Repetition cannot validate the generator.")
        st.write("USPS and FedEx windows and NOAA storm summaries inform assumptions. Current weather is a "
                 "dashboard overlay. Summit Goods is fictional. User records need explicit permission and "
                 "quality review before external validation. This sample contains no viewer records.")
    frame = sample()
    if frame.empty:
        return
    view = st.radio("Inspect", ["Observations", "Dictionary", "Frequencies"], horizontal=True)
    if view == "Dictionary":
        rows = [{"Field": key, "Role": role, "Meaning and unit": meaning, "Type": str(frame[key].dtype),
                 "Missing": frame[key].isna().sum(), "Unique": frame[key].nunique()}
                for key, (role, meaning) in FIELDS.items()]
        st.dataframe(rows, hide_index=True)
        st.caption("Unique counts exclude blanks. Pricing is from a later snapshot and would leak future context.")
    elif view == "Frequencies":
        field = st.selectbox("Group by", GROUPS + ["status", "deadline_missed", "split"])
        counts = frame[field].astype("string").fillna("Missing").value_counts()
        st.bar_chart(counts.rename("Rows"), color=TEAL, horizontal=True, height=260)
        st.caption(f"The largest group is {counts.index[0]} with {counts.iloc[0]} rows. Volumes reflect sampling.")
    else:
        st.dataframe(frame, height=218)
        selected = st.selectbox("Inspect sample row", frame.index.tolist())
        st.dataframe(frame.loc[selected].astype("string").rename("Value").to_frame())
        st.caption("Compare the original deadline and delivered timestamp. Missing delivery leaves both targets unknown.")


def cleaning():
    st.caption("Deliberately flawed classroom records · short IDs · observation cutoff January 10, 2025 UTC")
    normalize = st.checkbox("Standardize verified carrier spellings")
    convert = st.checkbox("Parse weights with an explicit oz suffix")
    missing = st.radio("Missing weight", ["Exclude row", "Retain for training-only imputation"], horizontal=True)
    raw, cleaned, fixed = clean_cases(normalize, convert, missing.startswith("Retain"))
    _, initial, _ = clean_cases(False, False, False)
    st.dataframe(raw, hide_index=True)
    st.write(f"**{len(raw) - len(initial)} initially flagged** · {fixed} repaired · "
             f"{len(raw) - len(cleaned)} excluded · {len(cleaned)} retained")
    st.dataframe(cleaned, hide_index=True)
    st.caption("Both copies of C are quarantined. The 310 oz value is unusual but within simulator limits. "
               "Retaining D postpones its weight imputation until training. Dropping incomplete cases can change the mix.")


def eda():
    data = sample()
    if data.empty:
        return
    view = st.selectbox("Analysis", ["Distribution", "Boxplot", "Relationships", "Correlation", "Frequency", "Late share"])
    data = data.assign(month=data.accepted_at.dt.month)
    groups = GROUPS + ["month", "status"]
    if view in ("Frequency", "Late share"):
        group = st.selectbox("Break down by", groups)
        stats = data.groupby(group).deadline_missed.agg(["size", "count", "mean"])
        field = "size" if view == "Frequency" else "mean"
        if stats[field].notna().any():
            st.bar_chart(stats[field].rename(view), horizontal=True, color=TEAL, height=260)
        st.caption("Size counts rows. Count includes known labels only. Mean is the fraction late among those cases. "
                   "Rare positives can make an always-on-time rule look accurate. Check the denominator.")
        st.dataframe(stats)
        return
    if view == "Correlation":
        labels = ["Days", "Oz", "Length", "Width", "Height", "Late", "Holiday"]
        matrix = data[NUMBERS].set_axis(labels, axis=1).corr()
        cells = matrix.rename_axis("Feature").reset_index().melt("Feature")
        chart = alt.Chart(cells).mark_rect().encode(
            x=alt.X("Feature:N", sort=labels, axis=alt.Axis(labelAngle=-55, labelOverlap=False), title=None),
            y=alt.Y("variable:N", title=None, sort=labels, axis=alt.Axis(labelOverlap=False)),
            color=alt.Color("value:Q", scale=alt.Scale(domain=[-1, 1], scheme="redblue"),
                            legend=alt.Legend(orient="bottom", title="Pearson r", gradientLength=125)),
            tooltip=["Feature", "variable", "value"])
        st.altair_chart(chart.properties(height=345), use_container_width=True)
        st.caption("Hover over a cell for Pearson r. Blank cells lack variation or enough paired observations. "
                   "A strong association can arise from shared simulator inputs.")
        return
    x = st.selectbox("Measure", NUMBERS)
    values = data[x].dropna()
    if values.empty:
        st.info("No known measurements in this slice.")
        return
    chart = alt.Chart(data)
    if view == "Distribution":
        plot = chart.mark_bar(color=TEAL).encode(x=alt.X(x, bin=alt.Bin(maxbins=22)), y="count()",
                                                tooltip=[alt.Tooltip(x, bin=True), "count()"])
        note = "Each bar counts measurements in a range. Compare the mean and median for signs of skew."
    elif view == "Boxplot":
        group = st.selectbox("Compare groups", groups)
        plot = chart.mark_boxplot(color=TEAL).encode(x=alt.X(x, scale=alt.Scale(zero=False)), y=f"{group}:N")
        note = "Boxes span the central half. Investigate isolated points before discarding them."
    else:
        y = st.selectbox("Compare with", [col for col in NUMBERS if col != x])
        plot = chart.mark_circle(color=TEAL, opacity=0.4).encode(x=x, y=y, tooltip=[x, y, "carrier"])
        note = "Each dot represents one scenario. Overlapping dots may conceal repeated values. Association alone cannot establish cause."
    st.altair_chart(plot.properties(height=240), use_container_width=True)
    st.caption(note)
    summary = values.describe()
    summary["IQR"] = summary["75%"] - summary["25%"]
    summary["Variance"] = values.var()
    summary["Skewness"] = values.skew()
    st.dataframe(summary.rename(x).to_frame().T.round(3))
    st.caption(f"{len(values)} measured · {len(data) - len(values)} missing. Small groups give unstable estimates.")
