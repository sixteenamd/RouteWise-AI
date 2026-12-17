"""Small numerical examples paired with verified, full-precision evaluation results."""
import pandas as pd
import streamlit as st

from app_pages.lab.case_visuals import cards

# Definition, formula, example and interpretation. Examples are independent of the study.
GUIDE = {
    "MAE": ("Average size of a time error. Lower is better, in days.",
            r"\mathrm{MAE}=\frac1n\sum_i |y_i-\hat y_i|",
            "Errors of −1 and +3 days give (1 + 3) / 2 = 2 days."),
    "RMSE": ("Root mean squared error. Large misses count more. Lower is better, in days.",
             r"\mathrm{RMSE}=\sqrt{\frac1n\sum_i(y_i-\hat y_i)^2}",
             "The same errors give √((1 + 9) / 2) ≈ 2.24 days."),
    "Interval coverage": ("Share of deliveries inside their intervals. Aim for the nominal level with useful widths.",
                          r"\frac1n\sum_i \mathbf1\{L_i\le y_i\le U_i\}",
                          "Nine outcomes inside ten intervals give 90% coverage."),
    "Interval width": ("Span of an interval in days. Narrower is useful only if coverage holds up.",
                       r"W_i=U_i-L_i",
                       "A window from 2 to 5 days spans 3 days."),
    "Brier score": ("Mean squared probability error, unitless. Zero is perfect and one is worst.",
                    r"\mathrm{Brier}=\frac1n\sum_i(p_i-y_i)^2",
                    "A miss predicted at 80% and an on-time delivery at 30% miss risk give (0.04 + 0.09) / 2 = 0.065."),
    "Average precision": ("How well high scores concentrate actual misses. Higher is better. Compare with prevalence.",
                          r"\mathrm{AP}=\sum_k(R_k-R_{k-1})P_k",
                          "Ranked outcomes miss, on time, miss give ½ × 1 + ½ × ⅔ ≈ 0.833."),
    "Precision": ("Fraction of flagged parcels that missed. Higher means fewer false alarms per flag.",
                  r"P=TP/(TP+FP)", "Three actual misses among four alerts give 75% precision."),
    "Recall": ("Fraction of actual misses flagged. Higher means fewer misses go undetected.",
               r"R=TP/(TP+FN)", "Flagging three of five actual misses gives 60% recall."),
    "Calibration": ("Compare average predicted risk with the miss fraction in the same score band. Smaller gaps are better.",
                    r"\bar p_B=\frac{\sum_{i\in B}p_i}{|B|},\quad f_B=\frac{\sum_{i\in B}y_i}{|B|}",
                    "If 20 parcels average 30% risk and 8 miss, the observed 40% is 10 percentage points higher."),
}


def coverage(report, forest):
    rows = []
    for name, result in (("Ridge", report["objectives"]["duration"]), ("Random forest", forest)):
        if result:
            rows.append({"Model": name, **{period.title(): result[period]["interval_holdout_coverage"]
                                           for period in ("holdout", "stress")}})
    table = pd.DataFrame(rows).set_index("Model")
    st.bar_chart(table, stack=False, color=["#177266", "#ad642f"], height=200)
    for name, row in table.iterrows():
        st.write(f"**{name}** · {row.Holdout:.1%} holdout → {row.Stress:.1%} stress")
    if not forest:
        st.info("Forest coverage is unavailable because its report could not be verified.")
    cfg = report["stress_config"]
    st.write(f"The stress simulation adds {cfg['fixed_slowdown_days']} handling days, scales weather penalties "
             f"by {cfg['weather_scale']}× and raises disruption probability to {cfg['disruption_probability']:.0%}. "
             "Larger errors now fall outside margins learned in 2023. This distribution shift is different "
             "from changing one parcel’s weather. Neither interval guarantees delivery.")


def metrics(run, fit, report, forest):
    st.subheader("Metrics guide")
    st.write("Duration errors compare days. The risk model predicts a probability of a binary event. "
             "A miss is a class label, so an error measured in transit days cannot evaluate that probability.")
    key = st.selectbox("Metric", list(GUIDE), key="case_metric")
    definition, equation, worked = GUIDE[key]
    st.markdown(f"**{key}** · {definition}")
    st.latex(equation)
    st.caption("Illustrative arithmetic · " + worked)
    with st.expander("Formula symbols"):
        st.write("n parcels are indexed by i. For duration, y is elapsed days, ŷ is the prediction and L, U "
                 "are its bounds. The indicator is 1 inside the window and 0 outside. For classification, "
                 "y is 1 for a miss and 0 otherwise, p is predicted risk. TP, FP and FN are true positives, "
                 "false positives and false negatives. k indexes decreasing thresholds, with precision P and "
                 "recall R starting at R₀ = 0. B is a probability band with |B| parcels and f is its miss fraction.")
    st.markdown("#### RouteWise evidence · synthetic outcomes")
    duration = report["objectives"]["duration"]
    delay = report["objectives"]["delay"]
    risk = delay["holdout"]
    if key in ("MAE", "RMSE"):
        field = key.lower() + "_days"
        value = duration["holdout"][field]
        cards(("Ridge · 2025", f"{value:.3f} days", key),
              ("Median baseline", f"{duration['holdout']['baseline_'+field]:.3f} days", "2025 comparison"),
              ("Ridge · stress", f"{duration['stress'][field]:.3f} days", "Shifted simulator"))
        st.write("Ridge beats a constant median on the holdout. Error grows under changed assumptions. "
                 "RMSE above MAE reflects variation in error sizes.")
    elif key == "Interval coverage":
        coverage(report, forest)
    elif key == "Interval width":
        low, high = run.case["interval"]
        st.write(f"For this Ridge case, {high:.3f} − {low:.3f} = **{high-low:.3f} days** before calendar "
                 f"rounding. Twice the margin is {2*fit['margin']:.3f} days. The zero floor can shorten the span. "
                 "The pinned report does not provide mean width.")
    elif key in ("Precision", "Recall"):
        rows = {r["threshold"]: r for r in delay["precision_recall"]}
        t = st.select_slider("Flag when service risk reaches", list(rows), value=0.4, format_func=lambda x: f"{x:.0%}")
        cards(("Precision", f"{rows[t]['precision']:.1%}", "Of flagged parcels"),
              ("Recall", f"{rows[t]['recall']:.1%}", "Of actual misses"),
              ("Selected parcel", "Flagged" if run.case["delay_risk"] >= t else "Below cutoff",
               f"{run.case['delay_risk']:.1%} service risk"))
        st.write("These 2025 threshold results show a trade-off. Higher cutoffs reduce false alarms "
                 "but can overlook misses. The dashboard displays a probability and uses no such alert rule.")
    elif key == "Calibration":
        group = st.selectbox("Holdout score band", risk["calibration"],
                             format_func=lambda g: " to ".join(f"{v:.0%}" for v in g["range"]))
        diff = group["observed_frequency"] - group["mean_probability"]
        st.write(f"Across {group['count']:,} parcels, mean predicted risk was {group['mean_probability']:.1%} "
                 f"and {group['observed_frequency']:.1%} missed. Observed minus predicted is "
                 f"{100*diff:+.2f} percentage points. A group average cannot promise an individual outcome.")
    else:
        field = "brier" if key == "Brier score" else "average_precision"
        stress = delay["stress"]
        cards(("2025 holdout", f"{risk[field]:.3f}", f"{risk['positive_count']:,} service misses"),
              ("Constant baseline", f"{risk['baseline_'+field]:.3f}", "Training late rate"),
              ("Stress", f"{stress[field]:.3f}", f"Baseline {stress['baseline_'+field]:.3f}"))
        st.write("The calibrated classifier beats the constant probability on the holdout but loses under stress."
                 if field == "brier" else
                 "The holdout model ranks misses better than the constant score. Stress has far more misses, "
                 "so higher AP alone does not demonstrate a more reliable probability.")
    st.caption("The public-profile report does not publish R², F1 or ROC-AUC. No real carrier accuracy is implied.")
