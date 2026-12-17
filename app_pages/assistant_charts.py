"""Viewer-only analytical snapshots. No provider-generated labels, data or markup."""

import pandas as pd
import streamlit as st


def render_report(report, key):
    frame = pd.DataFrame(report["table"])
    if not frame.empty:
        label = frame.columns[-1]
        if report["unit"] == "%":
            frame[label] = pd.to_numeric(frame[label]) * 100
    if len(frame) > 1:
        chart = frame.dropna(subset=[label]).set_index("Group")[[label]]
        if not chart.empty:
            if report["group"] == "month":
                st.line_chart(chart, height=180, color="#087D78")
            else:
                st.bar_chart(chart, height=180, color="#087D78")
    with st.expander("Calculation details & CSV"):
        for detail in report["details"]:
            st.caption(detail)
        if not frame.empty:
            fmt = {"$": "$%.2f", "count": "%d"}.get(report["unit"], "%.3f")
            if report["unit"] == "%":
                fmt = "%.1f%%"
            st.dataframe(
                frame, hide_index=True, column_config={label: st.column_config.NumberColumn(format=fmt)}
            )
            frame["Source"] = report["source"]
            frame["Filters"] = report["details"][1]
            st.download_button(
                "Download analysis CSV",
                frame.to_csv(index=False),
                "routewise-analysis.csv",
                "text/csv",
                key="analysis_" + key,
                on_click="ignore",
            )
