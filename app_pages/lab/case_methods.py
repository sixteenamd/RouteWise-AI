"""Project-specific data, fitted pipelines and chronological evidence."""
import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from app_pages.lab.case_visuals import cards
from app_pages.lab.methodology import SOURCE
from src.education.prediction_workflow import FIXED_SETTINGS, explore_duration
from src.ml_lab.case_study import comparison, preview, reduction
from src.ml_lab.data import FIELDS
from src.us_simulation.simulator import WEATHER


def data(report, forest):
    intake = report["intake"]
    counts = intake["status_counts"]
    st.subheader("Where the outcomes come from")
    cards(("Generated", f"{intake['input_rows']:,}", "Public-profile simulator"),
          ("Delivered", f"{counts['delivered']:,}", "Observed synthetic outcomes"),
          ("Unresolved", f"{counts['censored']:,}", "Observation ended"),
          ("Undelivered", f"{counts['undelivered']:,}", "No delivery time"))
    st.write("We lacked permissioned parcel histories with original promises and actual deliveries. "
             "A seeded simulator creates both. It adds handling variation, package effects, holiday pressure, "
             "weather penalties and random disruptions to a planned transit time.")
    st.write("The separate 120,000-row academic export supports research and refits. Neither that export, "
             "the earlier simulation, Amazon stop sequences nor historical USPS mail statistics trained these models.")
    with st.expander("Sources versus assumptions", expanded=True):
        st.markdown(
            "- **Public references.** USPS and FedEx descriptions inform typical service windows. "
            "Census ZIP areas approximate states. A federal holiday calendar supplies dates. "
            "NOAA Storm Events summaries from 2022–2023 supply 45% of the weather mixture. The rest is assumed.\n"
            "- **Simulator choices.** UPS timing, service weekdays, distance between state proxies, acceptance "
            "at 16:00 UTC, congestion and delays are assumptions. The seasonal storm summaries were compiled "
            "retrospectively. They do not describe a parcel's actual exposure or a forecast.\n"
            f"- [Public inputs]({SOURCE}PUBLIC_SHIPPING_DATA.md) · [Generator]({SOURCE}src/us_simulation/simulator.py) "
            f"· [Model report]({SOURCE}models/us_simulation_public/results.json)")
    st.markdown("#### Inspect synthetic records")
    st.caption("A deterministic replay of the first 100 scenarios for 2022 using the reviewed configuration. "
               "This small preview has its own mix of statuses.")
    frame = st.cache_data(preview, show_spinner=False)(report["config"])
    view = st.radio("Preview", ["Inputs", "Outcomes", "Feature dictionary"], horizontal=True)
    if view == "Feature dictionary":
        result = [(k, *FIELDS[k]) for k in frame if k in FIELDS]
        result.extend([
            ("observed_at", "Eligibility", "Timestamp when the outcome became known"),
            ("distance_miles", "Derived", "State reference points, 60 miles within state"),
            ("acceptance_month / weekday", "Derived", "Categorical UTC month and weekday"),
            ("holiday_pressure", "Derived", "One point near a federal holiday, one during peak season"),
            ("planned_calendar_days", "Derived", "Time from simulated handoff to service deadline"),
            ("promise_hours", "Risk only", "Same planned span expressed in hours"),
            ("weather_0 … weather_5", "Derived", "Binary flags in order: " + ", ".join(WEATHER)),
        ])
        st.dataframe(pd.DataFrame(result, columns=["Field", "Role", "Meaning"]), hide_index=True)
    else:
        status = st.selectbox("Observation status", ["All", *sorted(frame.status.unique())])
        if status != "All":
            frame = frame[frame.status == status]
        fields = (["carrier", "service", "origin_region", "destination_region", "weight_oz", "length_in",
                   "width_in", "height_in", "weather_scenario", "accepted_at", "promised_at"] if view == "Inputs"
                  else ["status", "duration_days", "deadline_missed", "accepted_at", "promised_at", "delivered_at", "observed_at"])
        st.dataframe(frame[fields], height=255)
    st.write("Duration is delivery minus acceptance in days. A miss means delivery after the original "
             "service deadline. An absent delivery gives neither label. Treating those parcels as on time "
             "would bias risk down. Estimates therefore describe delivered parcels only.")
    st.subheader("Four years, four jobs")
    d = report["objectives"]["duration"]["rows"]
    selected = f"{forest['rows']['selection']:,}" if forest else "Unavailable"
    cards(("2022 · Fit", f"{d['fit']:,}", "Learn transforms and models"),
          ("2023 · Calibrate", f"{d['calibration']:,}", "Set margins and risk mapping"),
          ("2024 · Select", selected, "Choose lowest duration MAE"),
          ("2025 · Holdout", f"{d['holdout']:,}", "Score after selection"))
    st.caption("Eligible delivered rows by simulated acceptance year. The selection count comes from the linked forest manifest.")
    st.write("Intake checks IDs, duplicate records, service codes, geography, measurements, timestamp order "
             "and when promises were recorded. Only outcomes observed by the relevant cutoff qualify. "
             "For selection this means observed before 2025. Training alone determines category lists, numeric "
             "medians and scaling. Later rows cannot teach the model their labels or influence those transforms.")
    st.write(FIXED_SETTINGS + " The Lab tuning exercises are independent experiments.")


def ridge(fit):
    st.subheader("Ridge regression · add the fitted terms")
    st.write("Regression estimates a number. Start with the intercept, multiply each transformed input by its "
             "fitted weight, then add the products. A positive term contributes days to this sum. The intercept "
             "is the algebraic starting point, not the delivery time for a typical parcel.")
    terms = fit["terms"]
    cards(("Intercept", f"{fit['intercept']:.4f} d", "Starting value"),
          ("Sum of terms", f"{terms.Days.sum():+.4f} d", f"{len(terms)} encoded inputs"),
          ("Raw prediction", f"{fit['raw_days']:.4f} d", "Floored at zero for display"))
    st.write("One-hot encoding switches on a column for each recognized category. The numeric pipeline fills "
             "missing values using training medians, adds fitted missingness flags where applicable and standardizes "
             "values. Even a zero weather flag can contribute after centering.")
    order = terms.Days.abs().sort_values(ascending=False).index
    ranked = terms.loc[order].reset_index(drop=True)
    n = st.slider("Terms to chart by absolute size", 3, 12, 6)
    labels = ranked.Feature.str.split("__").str[-1]
    labels = labels.replace({f"weather_{i}": f"Weather · {name}" for i, name in enumerate(WEATHER)})
    bars = ranked.assign(Term=labels.str.replace("_", " ")).head(n)
    chart = alt.Chart(bars).mark_bar(cornerRadius=3).encode(
        y=alt.Y("Term:N", sort=None, title=None, axis=alt.Axis(labelLimit=155, labelOverlap=False)),
        x=alt.X("Days:Q", title="Signed term (days)"),
        color=alt.condition(alt.datum.Days >= 0, alt.value("#116f64"), alt.value("#416ba2")),
        tooltip=["Feature", "Transformed", "Coefficient", "Days"])
    st.altair_chart(chart.properties(height=n*36+38), use_container_width=True)
    st.caption("These products decompose this fitted equation. Correlated inputs and the choice of coding "
               "affect the terms. They do not identify causes or isolated changes in transit time.")
    with st.expander("Every coefficient, transformed input and scaling statistic"):
        st.dataframe(ranked, hide_index=True)
        st.dataframe(fit["stats"], hide_index=True)
    st.write(f"Ridge shrinks large coefficients. Our fixed penalty strength α = {fit['alpha']} trades "
             "a closer training fit for less sensitivity to noise. Its effect depends on scaling and sample "
             "size. It is neither a percentage nor an added number of days.")
    with st.expander("Mathematics · prediction and training objective"):
        st.latex(r"\hat y_i=\max(0,b+\sum_{j=1}^p x_{ij}\beta_j)")
        st.latex(r"\min_{b,\beta}\ \Vert y-b\mathbf{1}-X\beta\Vert_2^2+\alpha\Vert\beta\Vert_2^2")
        st.write("i indexes parcels, j indexes the p transformed columns. X contains entries xᵢⱼ. "
                 "y contains elapsed-day labels and ŷᵢ is the displayed estimate. b is the unpenalized intercept, "
                 "1 is a vector of ones, β holds fitted weights and α controls shrinkage. Each squared norm "
                 "sums squared entries. Training uses the unclipped linear fit. Clipping occurs at inference.")


def risk(run, fit, report):
    st.subheader("Logistic regression · from score to probability")
    st.write("The positive class means delivery after the simulated service deadline. A separate model learns "
             "a linear score z. The sigmoid maps it between zero and one. A second logistic fit on 2023 scores "
             "and labels adjusts the mapping so groups of similar probabilities can better reflect miss frequencies.")
    cards(("Raw score", f"{fit['score']:.3f}", "Before sigmoid"),
          ("Raw probability", f"{fit['raw_probability']:.2%}", "Before calibration"),
          ("Service risk", f"{run.case['delay_risk']:.2%}", "Dashboard probability"))
    st.latex(r"\sigma(z)=1/(1+e^{-z}),\quad p=\sigma(az+c)")
    st.caption(f"e is Euler’s number. Fitted slope a = {fit['slope']:.5f}, offset c = {fit['offset']:.5f}. "
               "The probability p is conditional on delivery. Your requested date never enters this score.")
    z = np.linspace(-max(6, abs(fit["score"])+1), max(6, abs(fit["score"])+1), 181)
    curves = pd.DataFrame({"Score": z, "Raw": 1/(1+np.exp(-z)),
                           "Calibrated": 1/(1+np.exp(-(fit["slope"]*z+fit["offset"])))})
    line = alt.Chart(curves.melt("Score", var_name="Curve", value_name="Probability")).mark_line().encode(
        x="Score:Q", y=alt.Y("Probability:Q", axis=alt.Axis(format=".0%")),
        color=alt.Color("Curve:N", legend=alt.Legend(orient="bottom"), scale=alt.Scale(range=["#0b6b61", "#8094b4"])))
    dot = alt.Chart(pd.DataFrame({"Score": [fit["score"]], "Probability": [run.case["delay_risk"]]})).mark_point(
        filled=True, size=110, color="#a8541a").encode(x="Score:Q", y="Probability:Q", tooltip=["Score", "Probability"])
    st.altair_chart((line + dot).properties(height=210), use_container_width=True)
    st.caption("The orange dot is the selected service and weather case. Change either input to move it.")
    delay = report["objectives"]["delay"]
    st.write(f"Calibration is a checkable hypothesis. Holdout Brier was {delay['uncalibrated_brier']:.6f} "
             f"before and {delay['holdout']['brier']:.6f} after calibration. Lower is better, so the second "
             "fit did not improve this holdout score.")
    split = st.radio("Inspect calibration", ["Holdout", "Stress"], horizontal=True)
    bins = pd.DataFrame(delay[split.lower()]["calibration"])
    bins["Band"] = [f"{a:.0%}–{b:.0%}" for a, b in bins["range"]]
    chart = bins.rename(columns={"mean_probability": "Mean probability", "observed_frequency": "Observed misses"})
    st.bar_chart(chart, x="Band", y=["Mean probability", "Observed misses"], stack=False,
                 color=["#247166", "#517cbc"], height=230)
    st.caption("Compare the model average with the observed synthetic miss fraction in each band. "
               "Similar heights indicate closer calibration. Only groups with at least 30 cases appear.")
    st.dataframe(chart.drop(columns=["range"]), hide_index=True)
    st.write("A probability does not force a yes/no decision. Try different cutoffs under Metrics guide → Precision.")


def compare_models(run, report):
    st.subheader("Why Ridge won")
    other = explore_duration(run.shipment, run.dashboard(), "random_forest")
    if other.forest_unavailable:
        st.warning("The forest could not be verified or loaded. Ridge and historical scores remain available.")
    else:
        def summary(case):
            low, high = case["interval"]
            return f"{low:.2f}–{high:.2f} days · nominal 90%"
        cards(("Ridge · active", f"{run.case['days']:.2f} days", summary(run.case)),
              ("Forest · exploratory", f"{other.case['days']:.2f} days", summary(other.case)),
              ("Forest − Ridge", f"{other.case['days']-run.case['days']:+.2f} days", "Same parcel and scenario"))
        st.caption(f"Forest margin {other.forest_report['interval_radius_days']:.3f} days. "
                   "Only Ridge feeds ranking. Both share the separate logistic risk model.")
    st.markdown("#### Synthetic evaluation · lower is better")
    table = comparison(report)
    metric = st.radio("Error in days", list(table.columns), horizontal=True)
    st.bar_chart(table[[metric]].dropna(), color="#136f64", height=200)
    st.dataframe(table.apply(lambda column: column.map(lambda x: "Not applicable" if pd.isna(x) else f"{x:.3f}")))
    st.write(f"Ridge reduced selection MAE by {reduction(table,'Selection MAE','Random forest'):.1%} "
             "relative to the forest. The team made its choice before looking at the holdout. "
             "The baseline always predicts the 2022 median, ignoring the parcel.")
    for ref in ("Random forest", "Training median"):
        st.write(f"**Against {ref.lower()} on holdout** · "
                 f"{reduction(table,'Holdout MAE',ref):.1%} lower MAE · "
                 f"{reduction(table,'Holdout RMSE',ref):.1%} lower RMSE")
    st.write("The forest averages branches that can capture interactions. Ridge is easier to inspect and "
             "generalized better here. A different simulator or population could reverse the result. " + FIXED_SETTINGS)
