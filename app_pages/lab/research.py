"""Results from pinned reports and a reproducible tariff audit."""
import altair as alt
import pandas as pd
import streamlit as st

from scripts.audit_precision import audit
from src.education.prediction_workflow import (
    FIXED_SETTINGS, INTERVAL, MODEL_LABELS, TRAINING, duration_rows, reviewed_forest_report,
)
from src.ml_lab.data import evidence
from src.us_simulation.lab import load_public_report

TOPICS = ("Model selection", "Holdout and baselines", "Reliability", "Recorded thresholds",
          "Weather and importance", "Severe stress", "Expanded evaluation", "Experimental refit", "Pricing audit")


def reliability(bins):
    points = pd.DataFrame(bins)
    line = alt.Chart(pd.DataFrame({"x": [0, 1], "y": [0, 1]})).mark_line(
        color="#98a6ae", strokeDash=[5, 5]).encode(x="x:Q", y="y:Q")
    dots = alt.Chart(points).mark_line(point=True, color="#08766b").encode(
        x=alt.X("mean_probability:Q", title="Mean predicted probability"),
        y=alt.Y("observed_frequency:Q", title="Observed event fraction"),
        tooltip=["mean_probability", "observed_frequency", "count"])
    st.altair_chart((line + dots).properties(height=215), use_container_width=True)
    st.caption("Above the dashed equality line, misses occurred more often than predicted. Each point represents a bin.")


def duration_scores(report, forest_report):
    with st.expander("Compare synthetic evaluation results"):
        scores = report["selection_mae_days"]
        ridge = report["objectives"]["duration"]
        for column, (key, holdout) in zip(st.columns(2), duration_rows(report)):
            name = MODEL_LABELS[key]
            with column.container(border=True, key=f"rw_panel_duration_{key}"):
                st.write(f"**{name}**")
                st.write(f"2024 selection MAE · **{scores[key]:.3f} days**")
                st.write(f"2025 holdout MAE · **{holdout['mae_days']:.3f} days**")
                st.write(f"2025 holdout RMSE · **{holdout['rmse_days']:.3f} days**")
                duration = ridge if key == report["duration_model"] else forest_report
                if duration:
                    normal = duration["holdout"]["interval_holdout_coverage"]
                    stress = duration["stress"]["interval_holdout_coverage"]
                    st.write(f"{name} interval coverage · **{normal:.1%}** holdout · **{stress:.1%}** stress")
                else:
                    st.caption("Random forest interval coverage is unavailable without its verified evaluation report.")
        holdout = ridge["holdout"]
        st.caption(f"Ridge was selected using 2024 MAE. The training-median baseline scored "
                   f"{holdout['baseline_mae_days']:.3f} days MAE and {holdout['baseline_rmse_days']:.3f} days RMSE "
                   "on the 2025 synthetic holdout.")


def research(topic=None):
    if topic is None:
        topic = st.selectbox("Research results", TOPICS)
    if topic == "Pricing audit":
        summary, rows = audit()
        st.write(f"**{summary['cases']} tariff checks** · {summary['checked_tariff_values']} reference values · "
                 f"{summary['reference_inside_pct']:.1f}% within bounds · central MAE {summary['central_mae_usd']:.2f} USD")
        st.caption("Precision v2 · local reproduction of scripts/audit_precision.py. Supplied zones and modeled "
                   "assumptions test tariff cells. Paid charges and real delivery outcomes remain unknown.")
        st.dataframe(pd.DataFrame(rows), hide_index=True)
        return
    if topic == "Expanded evaluation":
        source = evidence("expanded.json")
        st.write("**Independent academic v2 evaluation** · 120,000 generated rows · seed 182071. "
                 "The pinned model was scored against planned duration and a fixed historical late rate. "
                 "Separate stress uses 1.7× weather, 22% disruptions and 0.5 extra handling days.")
        st.dataframe(pd.DataFrame({key: source[f"independent_synthetic_{key}"] for key in ("holdout", "stress")}))
        st.caption("Compare these columns within this study. The active research baseline uses a training median.")
        return
    refit = topic == "Experimental refit"
    report = evidence("refit.json") if refit else load_public_report()
    duration, risk = (report["objectives"][key] for key in ("duration", "delay"))
    normal, late = duration["holdout"], risk["holdout"]
    st.caption(f"{'Experimental refit' if refit else 'Active public profile'} · "
               f"{report['intake']['input_rows']:,} generated scenarios · seed {report['config']['seed']} · "
               f"{duration['rows']['holdout']:,} eligible 2025 deliveries")
    if topic == "Model selection" or refit:
        st.write(TRAINING)
        st.write(FIXED_SETTINGS)
        st.bar_chart(pd.Series(report["selection_mae_days"], name="Selection MAE in days"), color="#08766b",
                     horizontal=True, height=135)
        st.caption("Lower 2024 error favored Ridge. This comparison cannot establish why the forest trailed or "
                   "which algorithm would win on observed parcels.")
        if refit:
            st.write(f"Refit holdout MAE {normal['mae_days']:.3f} days · coverage {normal['interval_holdout_coverage']:.1%} · "
                     f"Brier {late['brier']:.3f} · average precision {late['average_precision']:.3f}. "
                     f"Under the trainer’s severe shift, MAE rose to {duration['stress']['mae_days']:.3f} days "
                     f"and Brier {risk['stress']['brier']:.3f} exceeded baseline {risk['stress']['baseline_brier']:.3f}. "
                     "The ordinary gains over the expanded evaluation were small and the shift problem persisted.")
        else:
            duration_scores(report, reviewed_forest_report())
            st.caption(INTERVAL)
    elif topic == "Holdout and baselines":
        rows = []
        for name, source, key in (("MAE (days)", normal, "mae_days"), ("RMSE (days)", normal, "rmse_days"),
                                  ("Brier", late, "brier"), ("Average precision", late, "average_precision")):
            score, baseline = source[key], source["baseline_" + key]
            rows.append({"Metric": name, "Model": score, "Constant": baseline,
                         "Error reduction": f"{1-score/baseline:.1%}" if key != "average_precision" else "Higher is better"})
        st.dataframe(pd.DataFrame(rows).round(4), hide_index=True)
        st.write(f"**{normal['interval_holdout_coverage']:.1%}** empirical coverage for a 90% target. "
                 "The training median misses differences among parcels. The training late rate gives everyone "
                 "the same risk. Average precision summarizes ranking, separate from accuracy. Brier measures "
                 "squared probability error, so interpreting it as a percentage misclassified would be incorrect.")
        old = duration["legacy_on_same_cohorts"]["holdout"]
        st.caption(f"Earlier bundle scored on these same generated cases · MAE {old['mae_days']:.3f} days. "
                   "The public-profile change yielded a small difference.")
    elif topic == "Reliability":
        reliability(late["calibration"])
        st.write(f"Raw Brier {risk['uncalibrated_brier']:.6f} · sigmoid-calibrated {late['brier']:.6f}. "
                 "The second logistic fit produced nearly identical loss, with a slight increase.")
        st.caption("Only bins with at least 30 observations appear in the active report.")
    elif topic == "Recorded thresholds":
        st.dataframe(pd.DataFrame(risk["precision_recall"]).round(4), hide_index=True)
        st.caption("Only recorded operating points with at least 30 alerts are shown. Precision counts true misses "
                   "among alerts. Recall counts alerted cases among actual misses. Explore other thresholds with practice predictions.")
    elif topic == "Weather and importance":
        key = st.radio("Objective", ["duration", "delay"], horizontal=True)
        metric = "mae_days" if key == "duration" else "brier"
        result = report["objectives"][key]
        st.bar_chart(pd.Series(result["importance"], name=f"Increase in {metric}").sort_values(),
                     horizontal=True, color="#08766b", height=220)
        st.write(f"Holdout {metric} · with weather {result['holdout'][metric]:.3f} · "
                 f"refit without weather {result['without_weather'][metric]:.3f}.")
        st.caption("Shuffling geography and planning disrupts the simulator’s timing signal. Generated hazards "
                   "add delays beyond the original plan, making weather informative for misses. Bars are error "
                   "changes in the selected metric, with no causal or percentage interpretation.")
    elif topic == "Severe stress":
        rows = {}
        for label, field in (("Ordinary", "holdout"), ("Severe", "stress")):
            d, r = duration[field], risk[field]
            rows[label] = {"MAE (days)": d["mae_days"], "RMSE (days)": d["rmse_days"],
                           "Coverage": d["interval_holdout_coverage"], "Brier": r["brier"],
                           "Baseline Brier": r["baseline_brier"], "Average precision": r["average_precision"],
                           "Late share": r["baseline_average_precision"]}
        table = pd.DataFrame(rows)
        metric = st.selectbox("Compare ordinary and severe conditions", table.index.tolist(), index=2)
        st.bar_chart(table.loc[metric].rename(metric), color="#08766b", horizontal=True, height=145)
        st.write(f"Ordinary **{table.loc[metric, 'Ordinary']:.3f}** · severe **{table.loc[metric, 'Severe']:.3f}**")
        st.caption("Higher coverage means fewer misses of the interval. Lower MAE, RMSE and Brier are better. "
                   "Coverage and late share are fractions.")
        st.dataframe(table.round(4))
        stress = report["stress_config"]
        st.write(f"Weather effects scale to {stress['weather_scale']:g}×, disruptions rise from "
                 f"{report['config']['disruption_probability']:.0%} to {stress['disruption_probability']:.0%} "
                 f"and handling adds {stress['fixed_slowdown_days']:g} days. "
                 "Many low-scored parcels now miss. Confident underestimates hurt squared loss more than the "
                 "constant forecast. Higher prevalence lifts the ranking baseline and can boost average precision.")
        with st.expander("Inspect severe-shift calibration"):
            reliability(risk["stress"]["calibration"])
