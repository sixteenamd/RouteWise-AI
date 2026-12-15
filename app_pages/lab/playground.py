"""Session-local experiment controls and results."""
import altair as alt
import numpy as np
import pandas as pd
import streamlit as st
from sklearn.calibration import calibration_curve
from sklearn.metrics import precision_recall_curve, roc_curve

from app_pages.lab.research import reliability, research
from src.ml_lab.data import practice_data
from src.ml_lab.experiments import (
    CLASSIFIERS, FEATURES, REGRESSORS, Setup, failure_pair, finalize, predict, run, threshold_scores,
)

PRACTICE = "Independent practice simulation · 960 generated rows · seed 750 · no dashboard training data"


def settings(algorithm, objective, **options):
    if algorithm in ("Ridge", "Lasso", "Elastic Net", "Logistic"):
        options["alpha"] = st.select_slider("Penalty strength", [0.01, 0.1, 1.0, 10.0, 100.0], value=1.0,
                                            help="Larger means more shrinkage. Logistic uses C = 1 / strength.")
    if algorithm in ("Tree", "Forest", "Boosting"):
        options["depth"] = st.slider("Maximum tree depth", 1, 12, 4)
    if algorithm in ("Forest", "Boosting"):
        options["trees"] = st.slider("Number of trees", 5, 50, 20, step=5)
    if algorithm == "Boosting":
        options["rate"] = st.slider("Learning rate", 0.01, 0.5, 0.1)
    return Setup(objective, algorithm, **options)


def comparison(result):
    training, valid = result["training"], result["validation"]
    frame = pd.DataFrame([training["model"], valid["model"], valid["baseline"]],
                         index=["Training", "Validation", "Baseline"])
    st.dataframe(frame.rename(columns={"Average precision": "AP", "ROC-AUC": "AUC"}).round(4))
    if "Brier" in frame:
        st.caption("AP = average precision · AUC = area under the ROC curve. Higher is better for both. Lower Brier is better.")
    train, validation, test = result["sizes"]
    st.caption(f"{train} training · {validation} validation · {test} reserved test cases. "
               "A large gap can signal overfitting. Judge against the validation baseline.")
    return valid


def classification(valid):
    actual, prob = valid["actual"], valid["prediction"]
    threshold = st.slider("Flag a possible miss at", 0.0, 1.0, 0.5, 0.01)
    counts = threshold_scores(actual, prob, threshold)
    st.write("**Confusion matrix** · rows are actual outcomes")
    st.dataframe(pd.DataFrame({"No alert": [counts["TN"], counts["FN"]],
                               "Alert": [counts["FP"], counts["TP"]]}, index=["On time", "Miss"]))
    st.caption("Top row · true negatives and false positives. Bottom row · false negatives and true positives.")
    st.dataframe(pd.DataFrame([{k: v for k, v in counts.items() if len(k) > 2 or k == "F1"}]).round(3), hide_index=True)
    st.caption("Undefined ratios are blank. Changing the threshold changes alerts. The underlying probabilities stay fixed.")
    if len(np.unique(actual)) < 2:
        st.info("Ranking curves require both classes.")
        return
    view = st.radio("Inspect performance", ["ROC", "Precision–recall", "Calibration"], horizontal=True)
    if view == "Calibration":
        observed, mean = calibration_curve(actual, prob, n_bins=6)
        bins = np.digitize(prob, np.linspace(0, 1, 7)[1:-1], right=True)
        counts = np.bincount(bins)
        reliability(pd.DataFrame({"observed_frequency": observed, "mean_probability": mean, "count": counts[counts > 0]}))
        return
    if view == "ROC":
        x, y, _ = roc_curve(actual, prob)
        labels = ["False positive rate", "Recall"]
        st.caption("Each point uses a different threshold. Toward the upper left, fewer on-time shipments are flagged at a given recall.")
    else:
        y, x, _ = precision_recall_curve(actual, prob)
        labels = ["Recall", "Precision"]
        st.caption("Follow the curve to see how many alerts are correct as you catch more actual misses.")
    frame = pd.DataFrame({labels[0]: x, labels[1]: y, "order": range(len(x))})
    st.altair_chart(alt.Chart(frame).mark_line(color="#08766b").encode(
        x=labels[0], y=labels[1], order="order", tooltip=labels).properties(height=210), use_container_width=True)


def regression(result, data):
    config = result["config"]
    valid = result["validation"]
    if st.radio("Plot", ["Fitted relationship", "Residuals"], horizontal=True) == "Residuals":
        values = pd.DataFrame({"Predicted days": valid["prediction"],
                               "Residual": valid["actual"] - valid["prediction"]})
        plot = alt.Chart(values).mark_circle(opacity=0.45, color="#08766b").encode(x="Predicted days", y="Residual")
        st.caption("Positive residuals mean the delivery took longer than predicted. Look for runs of misses.")
    else:
        grid = data[list(config.columns)].iloc[[0] * 80].copy()
        grid["planned_calendar_days"] = np.linspace(1, 10, 80)
        grid["weight_oz"] = 40.0
        grid["weather"] = "Clear"
        values = pd.DataFrame({"Planned days": grid.planned_calendar_days,
                               "Predicted days": predict(result["model"], grid, "duration")})
        plot = alt.Chart(values).mark_line(color="#08766b").encode(x="Planned days", y="Predicted days")
        st.caption("Vary planned time for a clear, 40 oz scenario with other inputs fixed. Steps show decision "
                   "boundaries. Some hypothetical combinations may be uncommon.")
    st.altair_chart(plot.properties(height=210), use_container_width=True)


def playground(late):
    st.caption(PRACTICE)
    objective = "late" if late else "duration"
    algorithm = st.selectbox("Practice model", CLASSIFIERS if late else REGRESSORS)
    config = settings(algorithm, objective, baseline="Late rate" if late else "Median")
    if not late:
        st.caption("Ridge and forest were project candidates. The other algorithms are supplemental. "
                   "To compare models, run two settings and expand the recent results.")
    st.caption("Five inputs · planned time, weather, state distance, weight and holiday pressure. "
               "Train on 2022–23, validate on 2024. Practice probabilities are raw scores.")
    key = f"lab_{objective}_run"
    history = st.session_state.setdefault(f"lab_{objective}_history", {})
    if st.button("Run experiment", type="primary"):
        result = run(practice_data(), config)
        st.session_state[key] = result
        history[config] = {"Model": algorithm, "Settings": str(result["model"][-1]),
                           **result["validation"]["model"]}
        if len(history) > 6:
            history.pop(next(iter(history)))
    result = st.session_state.get(key)
    if result and config == result["config"]:
        valid = comparison(result)
        if late:
            classification(valid)
        else:
            regression(result, practice_data())
    elif result:
        st.info("Run the new settings to see their predictions.")
    if history:
        with st.expander("Compare recent practice runs", expanded=len(history) > 1):
            st.dataframe(pd.DataFrame(history.values()).round(4), hide_index=True)
    with st.expander("RouteWise research results"):
        research("Recorded thresholds" if late else "Model selection")


def tuning():
    st.caption(PRACTICE)
    depths = st.multiselect("Compare up to five depths", list(range(1, 13)), [1, 3, 6, 12], max_selections=5)
    if st.button("Run experiment", type="primary", disabled=len(depths) < 2):
        rows = []
        data = practice_data()
        for depth in sorted(depths):
            result = run(data, Setup(algorithm="Tree", depth=depth))
            tree = result["model"][-1]
            rows.append({"Depth": depth, "Nodes": tree.tree_.node_count, "Training": result["training"]["model"]["MAE"],
                         "Validation": result["validation"]["model"]["MAE"]})
        st.session_state["lab_grid"] = depths, pd.DataFrame(rows).set_index("Depth")
    previous, table = st.session_state.get("lab_grid", (None, None))
    if previous == depths:
        st.line_chart(table[["Training", "Validation"]], height=215)
        st.dataframe(table)
        st.write(f"Lowest validation MAE at depth **{table.Validation.idxmin()}**. More nodes require "
                 "more storage and deeper paths can cost more comparisons. Test data stayed outside this search.")


FAILURES = {
    "Underfitting": "Remove the squared term from a curved relationship. A line cannot follow both arms. Plot residuals and restore a bend.",
    "Overfitting": "Remove the depth limit. Extra leaves chase individual errors. Compare against the depth-four tree and prune on validation.",
    "Target leakage": "Give the model the true outcome as an input. Near-zero loss cannot transfer to dispatch. Audit timestamps and feature availability.",
    "Class imbalance": "Predict zero risk for everyone instead of using generator probabilities. Accuracy hides missed positives. Review recall and alert costs.",
    "Feature removal": "Replace the signal with a constant. Lost variation limits prediction. Audit missing inputs and repeat a controlled ablation.",
    "Distribution shift": "Add two days after fitting. Earlier patterns miss the new delay. Collect later labels and review bias by period.",
    "Poor calibration": "Cube the probabilities. Ordering is preserved but scores shrink. Recheck reliability on independent data before recalibrating.",
    "Corrupted data": "Triple every third validation measurement. A unit mismatch distorts predictions. Validate units at ingestion and monitor ranges.",
}


def failures():
    name = st.selectbox("Failure mechanism", list(FAILURES))
    st.write(FAILURES[name])
    binary = name in ("Class imbalance", "Poor calibration")
    st.caption("Seed 750 · 520 generated binary trials · threshold 0.5" if binary else
               "Seed 750 · toy duration = 2 + x² + noise · 120 training and 400 validation rows")
    if st.button("Run experiment", type="primary"):
        st.session_state["lab_failure"] = name, failure_pair(name)
    previous, table = st.session_state.get("lab_failure", (None, None))
    if previous == name:
        field = "Brier" if binary else "Validation MAE"
        st.bar_chart(table[field], horizontal=True, height=135, color="#08766b")
        st.dataframe(table.round(4))
        st.write(f"Change in {field} = **{table[field].diff().iloc[1]:+.4f}**. Negative means lower measured loss. "
                 "A leaked result is unusable regardless of its score.")
    with st.expander("Why more generated data did not resolve the project’s stress failure"):
        research("Experimental refit")


def summary(result, final):
    config = result["config"]
    key = "Brier" if config.objective == "late" else "MAE"
    change = final["model"][key] - final["baseline"][key]
    lines = [
        f"RouteWise practice study · {config.objective}", PRACTICE,
        f"Fit / validation / test counts {result['sizes']}. Split {config.split}.",
        f"Drop unknown targets. Missing input policy {config.cleaning}. Features {', '.join(config.columns)}.",
        f"Candidate {result['model'][-1]} · training baseline {config.baseline} ({result['constant']:.4f}).",
    ]
    for name, evaluation in (("Validation", result["validation"]), ("Test", final)):
        for kind in ("model", "baseline"):
            values = ", ".join(f"{k} {v:.4f}" for k, v in evaluation[kind].items() if v is not None)
            lines.append(f"{name} {kind} · {values}")
    lines.extend([f"Test {key} difference from baseline {change:+.4f}. Negative indicates lower error.",
                  "Check alert costs and reliability before staffing." if config.objective == "late" else
                  "Compare the size of timing misses to the customer’s scheduling buffer.",
                  "Synthetic delivered cases only. No calibrated uncertainty or real carrier validation. "
                  "Check stability on new periods and independently validate permissioned outcomes."])
    return "\n".join(lines)


def project():
    data = practice_data()
    st.caption(PRACTICE)
    objective = st.radio("1 · What decision are you supporting?", ["duration", "late"], horizontal=True,
                         format_func=lambda x: "Plan delivery time" if x == "duration" else "Prioritize late alerts")
    key = f"lab_project_{objective}"
    final_key = key + "_final"
    if final_key in st.session_state:
        st.info("This objective’s final report is locked for this session. Choose the other objective for a separate study.")
        report = st.session_state[final_key]
        st.text(report)
        st.download_button("Download experiment report", report, file_name=f"{objective}-study.txt")
        return
    with st.expander("2 · Review data and missingness"):
        st.dataframe(data[data.year < 2025].head(30))
        st.dataframe(data[data.year < 2025].isna().sum().rename("Missing in development").to_frame())
        st.write("Every 19th weight is deliberately hidden. Unknown outcomes are excluded in either policy. "
                 "Dropping missing inputs may also change the evaluation population.")
    cleaning = st.radio("3 · Missing inputs", ["Median", "Drop"], horizontal=True,
                        help="Median uses training rows only. Drop removes incomplete rows for the selected features.")
    columns = st.multiselect("4 · Inputs available at acceptance", [*FEATURES, "duration", "late"], list(FEATURES[:5]))
    split = st.radio("5 · Development split", ["Chronological", "Random"], horizontal=True)
    if split == "Random":
        st.info("This mixes earlier and later years within development. A future forecast calls for a chronological check.")
    late = objective == "late"
    baseline = st.selectbox("6 · Benchmark", ["Late rate", "Always on time"] if late else ["Median", "Mean"])
    algorithm = st.selectbox("7 · Candidate", CLASSIFIERS if late else REGRESSORS)
    config = settings(algorithm, objective, baseline=baseline, columns=tuple(columns), split=split, cleaning=cleaning)
    if not columns or not set(columns).issubset(FEATURES):
        st.warning("Choose at least one predictor and remove both outcome fields. Either would leak delivery information.")
        return
    if st.button("Run experiment", type="primary"):
        st.session_state[key] = run(data, config)
        history = st.session_state.setdefault(key + "_validation", [])
        candidate = st.session_state[key]
        history.append({"Candidate": str(candidate["model"][-1]), "Split": config.split,
                        "Cleaning": config.cleaning, "Features": ", ".join(config.columns),
                        **candidate["validation"]["model"]})
        del history[:-6]
    if st.session_state.get(key + "_validation"):
        with st.expander("Review validation runs before choosing"):
            st.dataframe(pd.DataFrame(st.session_state[key + "_validation"]).round(4), hide_index=True)
            st.caption("Compare candidates under the same split and inclusion policy. A different test population changes the question.")
    result = st.session_state.get(key)
    if result and config == result["config"]:
        comparison(result)
        st.write("Try a competing model before finalizing. Only one test result per objective is available this session.")
        if st.button("Finalize choice and evaluate 2025"):
            st.session_state[final_key] = summary(result, finalize(data, result))
            del st.session_state[key]
            st.rerun()
