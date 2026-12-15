"""Walk through decisions, real preprocessing and isolated validation demonstrations."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import streamlit as st
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.preprocessing import StandardScaler

from app_pages.lab.research import research
from src.education.deadline import arrival_window, assess_deadline
from src.education.geography import resolve_state
from src.education.prediction import DASHBOARD_WEATHER, evaluate_shipment, service_name
from src.ml_lab.data import practice_data
from src.ml_lab.experiments import Setup, partitions, radius
from src.us_simulation.lab import load_public_forest_report, load_public_report, load_public_simulation
from src.us_simulation.simulator import SERVICE_DAYS, scenario, scenario_features

ARCHITECTURE = {
    "Shipment": "ZIP areas, date, weight and dimensions → validated parcel, supported states and service calendar.",
    "Duration": "Parcel, service, plan and simulated weather → Ridge days and residual interval.",
    "Risk": "Scenario inputs and time until the service deadline → calibrated logistic miss probability.",
    "Price": "Parcel and dated tariffs → price evidence with fee and comparability limits. Entered quotes remain separate.",
    "Decision": "Arrival window and requested date → deadline fit. Comparable prices and preference rules guide ranking.",
    "Explanation": "Bounded results → local guidance or optional opt-in phrasing. OpenAI has no role in fitting or scoring the statistical models.",
}
GOVERNANCE = {
    "Review": "Reproduce a candidate offline, inspect schema and Skops types, pin manifest, model and reference hashes.",
    "Release": "Review a pull request, run Python 3.10 and 3.12 CI and verify the reviewed Streamlit release.",
    "Prediction": "Verify the bundle before inference. Keep the original estimate, interval and model version for later audit.",
    "Decision": "A user saves a choice. Track which services were chosen to detect selection effects.",
    "Delivery": "Record acceptance and delivery evidence with permission. Keep unknown outcomes separate.",
    "Measurement": "Pair original estimates with observed duration. Track MAE, interval coverage and missingness by time and lane.",
    "Future review": "Investigate drift and privacy constraints. Collect independent later outcomes before considering a reviewed refit.",
}


def flow(governance=False):
    items = GOVERNANCE if governance else ARCHITECTURE
    key = "lab_governance" if governance else "lab_architecture"
    selected = st.selectbox("Inspect a stage", list(items), key=key)
    groups = [[name] for name in items] if governance else [["Shipment"], ["Duration", "Risk", "Price"],
                                                           ["Decision"], ["Explanation"]]
    html = []
    for group in groups:
        cells = "".join(f'<span class="{"selected" if name == selected else ""}">{name}</span>' for name in group)
        html.append(f"<div>{cells}</div>")
    st.markdown('<div class="rw-lab-flow">' + "↓".join(html) + "</div>", unsafe_allow_html=True)
    st.write(f"**{selected}** · {items[selected]}")
    if governance:
        st.caption("Proposed monitoring loop · saved outcomes never trigger automatic training. Fictional records "
                   "stay separate from permissioned exports.")


def example_inputs(lane, weight, service, weather, shipping):
    origin, destination = lane.split(" → ")
    carrier, code = service
    parcel = dict(origin_zip=origin, destination_zip=destination, shipping_date=shipping, priority="Balanced",
                  length=14, width=10, height=8, weight=weight, mode="Personal")
    states = resolve_state(origin), resolve_state(destination)
    models, _ = load_public_simulation()
    options = evaluate_shipment(models, parcel, *states)
    selected = next(item for item in options if (item["carrier"], item["service"]) == service)
    day = date.fromisoformat(selected["proxy_date"])
    record = scenario(carrier, code, *states, day, weight * 16, (14, 10, 8), public_profile=True)
    frame = scenario_features(pd.DataFrame([record]), "duration", pd.Series([weather]))
    return selected["scenarios"][weather], frame, models["duration"][0][0], record


def features(compare=False):
    st.caption("Pinned dashboard estimators · synthetic outcomes · example box 14 × 10 × 8 in")
    lane = st.selectbox("Example ZIP areas", ["90210 → 80202", "10001 → 90001", "77002 → 75201"])
    weight = st.slider("Weight in pounds", 0.25, 20.0, 8.0, 0.25)
    service = st.selectbox("Service", list(SERVICE_DAYS), format_func=lambda pair: service_name(*pair))
    weather = st.selectbox("Modeled weather", DASHBOARD_WEATHER, index=2 if compare else 0)
    shipping = st.date_input("Example shipping date", date.today() + timedelta(days=1), min_value=date.today())
    if shipping is None:
        st.info("Choose a shipping date to inspect its calendar proxy.")
        return
    result, frame, transform, record = example_inputs(lane, weight, service, weather, shipping)
    if compare:
        original = example_inputs(lane, 8, service, "Clear", shipping)[0]
        st.write(f"**Same lane and service** · 8 lb Clear → {weight:g} lb {weather}")
        st.dataframe(pd.DataFrame([{"Scenario": label, "Days": row["days"], "Service risk": row["delay_risk"]}
                                   for label, row in [("Original", original), ("Revised", result)]]).round(4), hide_index=True)
        st.write(f"Duration change **{result['days']-original['days']:+.2f} days** · "
                 f"service risk change **{100*(result['delay_risk']-original['delay_risk']):+.1f} percentage points**.")
        st.caption("A joint scenario change cannot isolate an individual cause. Risk concerns the simulated "
                   "service deadline. No customer deadline enters either model.")
        with st.expander("Inspect permutation and ablation results"):
            research("Weather and importance")
        return
    st.write(f"**{shipping}** maps to simulated acceptance on **{record['accepted_at'].date()}**. "
             f"ZIP areas map to **{record['origin_region']} → {record['destination_region']}**. "
             "Map facilities, road lines and live weather overlays are separate.")
    view = st.radio("Transformation", ["Derived", "One-hot", "Standardized", "Full vector"], horizontal=True)
    if view == "Derived":
        st.dataframe(frame.iloc[0].astype(str).rename("Input").to_frame())
        st.caption("State reference points proxy miles. Planned days use the modeled service calendar. "
                   "Weather switches follow Clear, Snowstorm, Heavy rain, Extreme temperatures, Strong winds, Severe disruption.")
    elif view == "Standardized":
        scaler = transform.named_transformers_["numeric"][-1]
        columns = transform.transformers_[1][2]
        name = st.selectbox("Numeric field", columns, index=columns.index("weight_oz"))
        idx = columns.index(name)
        mean, scale, raw = scaler.mean_[idx], scaler.scale_[idx], frame[name].iloc[0]
        st.write(f"({raw:.3f} − {mean:.3f}) / {scale:.3f} = **{(raw-mean)/scale:.3f}** standard units.")
        st.caption("The mean and scale come from the frozen training transformer. Change the parcel weight and compare.")
    else:
        vector = transform.transform(frame)
        values = vector.toarray() if hasattr(vector, "toarray") else vector
        series = pd.Series(values[0], index=transform.get_feature_names_out(), name="Value")
        if view == "One-hot":
            st.bar_chart(series.filter(like="categorical__carrier_").rename(index=lambda x: x.split("_")[-1]),
                         horizontal=True, color="#08766b", height=160)
            st.caption("One carrier switch is active. Service and region have their own switches.")
        else:
            st.dataframe(series.to_frame())
            st.caption("This is the actual Ridge input vector after training-time transformations.")


def splitting():
    rows = load_public_forest_report()["rows"]
    st.write("**Active development timeline** · eligible simulated deliveries")
    st.markdown('<div class="rw-lab-flow"><div>' + "".join(
        f"<span>{year}<br>{name}<br>{count:,}</span>" for year, name, count in [
            (2022, "Fit", rows["fit"]), (2023, "Calibrate", rows["calibration"]),
            (2024, "Select", rows["selection"]), (2025, "Test", rows["holdout"])]) + "</div></div>", unsafe_allow_html=True)
    st.caption("Counts come from the reviewed duration comparison. The academic export suggests pooling 2022–23 "
               "for fit, 2024 for calibration and 2025 for testing when no separate selection year is required.")
    split = st.radio("Practice development split", ["Chronological", "Random"], horizontal=True)
    mistake = st.selectbox("Information available", ["Training only", "Scale before split", "Reveal target"])
    train, valid, _ = partitions(practice_data(), Setup(split=split))
    st.bar_chart(pd.DataFrame({"Training": train.year.value_counts(), "Validation": valid.year.value_counts()})
                 .fillna(0).sort_index(), height=175)
    st.caption("Independent practice rows · the random strategy lets later rows inform earlier predictions. "
               "The final 2025 sample is reserved.")
    if st.button("Run experiment", type="primary"):
        scores = []
        for policy in dict.fromkeys(["Training only", mistake]):
            fields = ["planned_calendar_days", "weight_oz", "distance_miles"]
            if policy == "Reveal target":
                fields.append("duration")
            x = train[fields].fillna(train[fields].median())
            z = valid[fields].fillna(train[fields].median())
            scaler = StandardScaler().fit(pd.concat([x, z]) if policy == "Scale before split" else x)
            model = Ridge(alpha=10).fit(scaler.transform(x), train.duration)
            scores.append({"Policy": policy, "Validation MAE": mean_absolute_error(valid.duration, model.predict(scaler.transform(z)))})
        st.dataframe(scores, hide_index=True)
        st.caption("A small score difference cannot excuse fitting scales on validation data. Providing duration "
                   "reveals the answer and makes the apparent gain unusable at dispatch.")


def uncertainty():
    data = practice_data().dropna(subset=["duration"])
    errors = data.duration - data.planned_calendar_days
    cal = errors[data.year == 2023]
    evaluation = errors[data.year == 2024]
    target = st.slider("Nominal coverage (%)", 50, 98, 90)
    margin = radius(cal, target / 100)
    estimate = st.slider("Illustrative plan in days", 1, 10, 3)
    actual = st.slider("Observed days", 1, 15, 4)
    deadline = st.slider("Customer allows this many days", 0, 14, 4)
    low, high = max(0, estimate - margin), estimate + margin
    start = date(2025, 5, 1)
    window = arrival_window(start, (low, high))
    label, _ = assess_deadline(window, start + timedelta(days=deadline))
    st.write(f"**{low:.2f}–{high:.2f} days** · width {high-low:.2f} · observation "
             f"{'inside' if low <= actual <= high else 'outside'} · {label}")
    st.write(f"2023 practice calibration · radius {margin:.2f} days · 2024 empirical coverage "
             f"**{(evaluation.abs() <= margin).mean():.1%}** for the planned-time baseline.")
    st.line_chart(pd.Series({i: 2*radius(cal, i/100) for i in range(50, 99, 2)}, name="Unclipped width (days)"),
                  x_label="Nominal coverage (%)", height=165, color="#08766b")
    st.caption("Choose sorted absolute error at rank ceil((n + 1) × target). Higher coverage generally widens "
               "the window. Clip below zero because elapsed time cannot be negative. The requested date uses "
               "whole calendar days rounded outward. The frozen Ridge model uses its own 2023 errors at 90%.")
    with st.expander("Active classifier reliability diagram"):
        research("Reliability")
