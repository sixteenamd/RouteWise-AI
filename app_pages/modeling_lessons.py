"""Short lessons alongside the reviewed duration explorer."""

import streamlit as st

from src.education.deadline import METHOD
from src.education.prediction_workflow import (
    ATTRIBUTION, DURATION, DURATION_METHOD, EXCLUDED_INPUTS, FIXED_SETTINGS, INPUTS, INTERVAL,
    PUBLIC_INPUTS, RISK, TRAINING,
)
from src.us_simulation.simulator import LOCATIONS


def render_lessons(report):
    data_scope = ""
    cohort_sizes = ""
    stress = ""
    if report:
        intake = report["intake"]
        statuses = intake["status_counts"]
        data_scope = (f" The generator produced {intake['input_rows']:,} shipments. Intake recorded "
                      f"{statuses['delivered']:,} delivered, {statuses['undelivered']:,} undelivered, "
                      f"and {statuses['censored']:,} censored cases.")
        duration, delay = (report["objectives"][key] for key in ("duration", "delay"))
        rows = duration["rows"]
        cohort_sizes = (f" The final duration evaluation used {rows['fit']:,} fit, {rows['calibration']:,} "
                        f"calibration, and {rows['holdout']:,} holdout deliveries.")
        shift = report["stress_config"]
        stress = (f" The stress generator used {shift['weather_scale']:g}× weather effects, added "
                  f"{shift['fixed_slowdown_days']:g} handling days, and set disruption probability to "
                  f"{shift['disruption_probability']:.0%}. The separate delay classifier scored "
                  f"{delay['holdout']['brier']:.3f} Brier on the normal holdout "
                  f"and {delay['stress']['brier']:.3f} under stress.")

    lessons = (
        (
            "Define the problem",
            "Start with one decision and a measurable outcome. For example, estimate how long a parcel may take "
            "so you can compare timing under the same conditions.",
            f"{DURATION} The explorer answers how two durations differ for the same shipment, selected service, "
            "and scenario. The separate service-deadline probability answers a different question.",
        ),
        (
            "Understand the data",
            "Inputs are the facts available when making a prediction. A label is the outcome used to learn or "
            "check it, such as elapsed time calculated after a delivery.",
            f"{INPUTS} Synthetic elapsed time is the duration label. Simulated delivery after the service "
            f"deadline is the risk label. {PUBLIC_INPUTS}{data_scope} "
            f"Fit and scoring require a delivered case observed by its cohort cutoff. {EXCLUDED_INPUTS}",
        ),
        (
            "Prepare the data",
            "Check field validity, choose how to represent categories and missing values, and learn those "
            "transformations from training data only. Looking at later outcomes when fitting can make a model "
            "look more accurate than it will be on new shipments.",
            "Intake checks IDs, allowed geography and services, package fields, and timestamp order. The pipeline "
            "makes indicator columns for categories such as carrier, service, and acceptance month. It fills "
            "missing numeric inputs with training medians, adds missingness indicators where applicable, and "
            f"scales numeric features. Later cohorts reuse those fitted transformations. Covered states are "
            f"{', '.join(LOCATIONS)}. Parcel limits are 4–320 oz and 4–24 inches per side. Each service uses the "
            "dashboard’s supported 2025 calendar proxy, then maps the interval to the entered shipping date.",
        ),
        (
            "Choose a model",
            "A regularized linear model is a simple starting point. It can miss interactions. A forest can "
            "capture interactions through branching rules and is harder to summarize. Compare both on held-out data.",
            f"{DURATION_METHOD['ridge']} {DURATION_METHOD['random_forest']} Ridge had lower 2024 selection MAE "
            "and remains the dashboard model. The forest is available for exploration with a separately verified artifact.",
        ),
        (
            "Train and tune",
            "Training learns model parameters from examples. Tuning compares settings chosen before training, "
            "such as the penalty strength or tree depth, using validation data. Reserve a later test set for "
            "the final check.",
            f"{FIXED_SETTINGS} Candidate choice was based on 2024 selection data. The app runs frozen estimators "
            "on shipment inputs. It does not fit or tune a model when you enter a shipment.",
        ),
        (
            "Evaluate",
            "Use early data to fit, separate data to calibrate intervals, a validation set to select a model, "
            "and a later holdout to check it. Compare errors and coverage with a simple baseline. Stress tests "
            "help show what can happen when conditions differ from training.",
            f"{TRAINING}{cohort_sizes} The duration baseline always predicts the training median. "
            f"The metric glossary defines MAE, RMSE, interval coverage, and the risk metrics.{stress}",
        ),
        (
            "Interpret and use results",
            "Use a point estimate with its interval and compare only like-for-like scenarios. Coverage is a group "
            "measurement. Carrier commitments and real delivery outcomes require carrier evidence.",
            f"{INTERVAL} {RISK} {METHOD} {ATTRIBUTION}",
        ),
        (
            "Improve and monitor",
            "Before operational use, obtain permissioned records with parcel features, service, original commitment, "
            "acceptance, delivered time, and unresolved outcomes. Independently validate on later shipments. "
            "After launch, monitor changes in routes, services and parcel mix, then compare errors and interval "
            "coverage once outcomes are known. Set thresholds and periodically review, recalibrate or withdraw models.",
            "The current results come from synthetic shipments. Validation on independent real carrier outcomes "
            "and ongoing monitoring would be required before using them to make real delivery commitments.",
        ),
    )
    st.caption("Follow each step from a general modeling practice to the method used in RouteWise.")
    for index, (title, practice, project) in enumerate(lessons, 1):
        with st.expander(f"{index}. {title}"):
            st.markdown("**In practice**")
            st.write(practice)
            st.markdown("**In RouteWise**")
            st.write(project)
