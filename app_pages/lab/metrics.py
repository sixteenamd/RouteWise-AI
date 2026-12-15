"""Metric cards, paired observations and probability scoring."""
from math import sqrt

import streamlit as st

from app_pages.lab.research import research

# Formula, interpretation, decision and pitfall.
CARDS = {
    "Regression": {
        "MAE": ("mean |y − ŷ|", "Mean absolute error gives each day missed equal weight. Lower is better for planning. It hides the direction of a late estimate."),
        "MSE": ("mean (y − ŷ)²", "Mean squared error penalizes large timing misses. Minimize it when large misses cost disproportionately more. Units are days squared."),
        "RMSE": ("√MSE", "Root mean squared error returns the squared-loss summary to days. Lower is better. A few large delays can dominate it."),
        "R²": ("1 − Σ(y − ŷ)² / Σ(y − mean(y))²", "Fraction of variation explained against the evaluation mean. Higher is better, and a poor model can score below zero. Undefined for constant durations."),
        "MAPE": ("100 × mean |(y − ŷ) / y|", "Mean absolute percentage error compares relative misses across trip lengths. Lower is better. Zero days break it and tiny durations dominate."),
        "Residual analysis": ("e = y − ŷ", "Plot individual misses against fitted days. Look for structure-free scatter near zero. A widening fan signals changing uncertainty even if average error is small."),
        "Prediction bias": ("mean(ŷ − y)", "Signed average forecast error. Aim near zero. Positive values overstate duration. Opposing misses can cancel."),
        "Baseline-relative improvement": ("100 × (1 − loss / baseline loss)", "Percent reduction versus the same cohort’s benchmark. Higher is better. A zero baseline makes the ratio undefined. A weak comparator inflates gains."),
    },
    "Classification": {
        "Accuracy": ("(TP + TN) / n", "Correct alert decisions per evaluated case. Higher is better with similar costs and balanced labels. Rare misses can be overlooked."),
        "Precision": ("TP / (TP + FP)", "Share of alerts that are real misses. Higher reduces unnecessary calls. Undefined without alerts."),
        "Recall": ("TP / (TP + FN)", "Share of actual misses flagged. Higher catches more late parcels. Undefined without misses and ignores false alarms."),
        "Specificity": ("TN / (TN + FP)", "Share of on-time parcels correctly left alone. Higher avoids needless review. Undefined without on-time cases."),
        "F1": ("2TP / (2TP + FP + FN)", "Harmonic mean of precision and recall when defined. Higher balances both. It ignores true negatives and alert costs."),
        "ROC-AUC": ("P(score⁺ > score⁻) + ½ P(tie)", "Area under the receiver operating characteristic curve. Higher ranks a random miss ahead of an on-time case more often. Requires both classes and does not measure calibration."),
        "Average precision": ("Σ (recallᵢ − recallᵢ₋₁) precisionᵢ", "Precision weighted by recall gains as alerts expand. Higher is better. Compare with prevalence because an easier mix can lift this score."),
        "Brier score": ("mean (p − y)²", "Mean squared probability error for an event. Lower rewards reliable parcel risk scores. A value of 0.15 cannot be read as 15% wrong."),
        "Log loss": ("−mean[y log p + (1 − y) log(1 − p)]", "Negative log likelihood per case. Lower rewards probability quality. A confident wrong alert at probability one has infinite loss."),
        "Probability calibration": ("mean(p in bin) ≈ mean(y in bin)", "Among similarly scored orders compare predicted and observed late shares. Close agreement is desirable. Small bins are noisy and agreement alone cannot rank cases."),
    },
    "Uncertainty": {
        "Interval coverage": ("mean 1[L ≤ y ≤ U]", "Fraction of delivery times inside the predicted range. Seek the nominal target alongside useful width. Huge ranges can cover everything."),
        "Interval width": ("mean(U − L)", "Average range of days offered to customers. Prefer narrower intervals at comparable coverage. Clipping at zero can change width."),
        "Nominal vs empirical": ("coverage gap = measured share − target", "Compare the requested coverage level with the observed fraction. Aim near zero. Group averages can mask lane failures."),
    },
    "Business": {
        "Shipping expenditure": ("Σ paid USD", "Sum recorded charges to track a budget. Lower for comparable volume and service is preferable. Missing prices are unknown."),
        "Average shipping cost": ("Σ paid USD / priced orders", "Mean charge per recorded shipment. Lower helps control unit cost. Review service mix before comparing months."),
        "Delivery duration": ("delivery time − acceptance time", "Elapsed handoff-to-delivery time. Shorter often helps, but measure comparable services with complete time zones."),
        "Requested deadline success": ("met / known requested outcomes", "Share arriving by the requested local date. Higher is better. Exclude unknown outcomes and report their count."),
        "Delivery slack": ("requested date − modeled window end", "Calendar days of buffer. Positive means room in the modeled plan. A buffer carries no guarantee."),
        "Recorded prediction MAE": ("mean |recorded days − original estimate|", "Retrospective miss size for paired deliveries. Lower is better. Replacing original predictions biases feedback."),
        "Price-estimate error": ("|paid USD − central estimate|", "Absolute cost miss on matched terms. Lower is better. Tariff checks alone cannot establish paid-price error."),
    },
}


def metrics():
    group = st.selectbox("Metric family", list(CARDS))
    name = st.selectbox("Metric", list(CARDS[group]))
    formula, note = CARDS[group][name]
    st.code(formula, language=None, wrap_lines=True)
    st.write(note)
    st.caption("y is the observed target, ŷ the estimate, p the event probability, L and U the bounds. "
               "TP and TN count correct alerts and correct non-alerts. FP and FN are false alarms and missed events.")
    with st.expander("Calculate two classroom examples", expanded=True):
        actual = st.number_input("Observed duration in days", 0.0, 30.0, 5.0)
        predicted = st.number_input("Predicted duration in days", 0.0, 30.0, 3.0)
        error = actual - predicted
        st.write(f"Pair with a second parcel predicted one day early. MAE = ({abs(error):.2f} + 1) / 2 "
                 f"= **{(abs(error)+1)/2:.2f} days**. RMSE = **{sqrt((error**2+1)/2):.2f} days**.")
        p = st.slider("Estimated late probability", 0.0, 1.0, 0.2)
        event = int(st.checkbox("This parcel missed its service deadline"))
        st.write(f"Single-case Brier contribution = ({p:.2f} − {event})² = **{(p-event)**2:.4f}**. Average these across parcels.")
    with st.expander("Compare the actual synthetic evaluation"):
        research("Holdout and baselines")
