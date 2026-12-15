from datetime import date

import skops.io
import streamlit as st

from src.us_simulation.lab import load_simulation, predict_scenario
from src.us_simulation.simulator import LOCATIONS, SERVICE_DAYS, WEATHER, distance_miles, holiday_pressure

DISCLAIMER = "Synthetic-data simulation — not a validated real-world forecast."


def render():
    st.header("U.S. Delivery Simulation Lab")
    st.warning(DISCLAIMER)
    st.caption(
        "Compare hypothetical parcel scenarios. Carrier names identify simulated service categories. "
        "The lab uses no carrier quotes, tracking data, NOAA measurements, or live forecasts."
    )
    try:
        models, report = st.cache_resource(load_simulation)()
    except (OSError, KeyError, ValueError, skops.io.exceptions.UntrustedTypesFoundException):
        st.error("The synthetic simulation bundle could not be loaded.")
        return

    st.markdown("**Earlier simulation study** · [Original bundle and evaluation]"
                "(https://github.com/sixteenamd/RouteWise-AI/blob/main/models/us_simulation/results.json)")
    st.caption(f"Seed {report['config']['seed']} · {report['intake']['input_rows']:,} generated scenarios. "
               "The controls and scores below use the earlier simulator. The Delivery Dashboard uses a later "
               "public-profile fit with published service windows and seasonal weather priors.")

    with st.form("us_delivery_simulation"):
        a, b = st.columns(2)
        carrier, service = a.selectbox(
            "Simulated carrier service", tuple(SERVICE_DAYS),
            format_func=lambda choice: f"{choice[0]} · {choice[1].replace('_', ' ').title()}",
        )
        day = b.date_input(
            "Historical simulation date (2025, UTC)", date(2025, 11, 24),
            min_value=date(2025, 1, 1), max_value=date(2025, 12, 15),
            help="Choose a simulated carrier-acceptance date from January 1 through December 15, 2025.",
        )
        origin = a.selectbox("Origin state", tuple(LOCATIONS), index=1)
        destination = b.selectbox("Destination state", tuple(LOCATIONS), index=3)
        weight = a.number_input("Weight (oz)", 4.0, 320.0, value=32.0)
        length = b.number_input("Length (in)", 4.0, 24.0, value=12.0)
        width = a.number_input("Width (in)", 4.0, 24.0, value=8.0)
        height = b.number_input("Height (in)", 4.0, 24.0, value=6.0)
        first = a.selectbox("Weather scenario A", tuple(WEATHER))
        second = b.selectbox("Weather scenario B", tuple(WEATHER), index=1)
        submitted = st.form_submit_button("Compare simulated scenarios", type="primary")

    if submitted:
        try:
            deadline, outcomes = predict_scenario(
                models, carrier, service, origin, destination, day, weight,
                (length, width, height), (first, second),
            )
        except ValueError as error:
            st.error(str(error))
        else:
            st.subheader("Simulated results")
            pressure = ("Typical", "Elevated", "High")[holiday_pressure(day)]
            st.caption(
                f"{pressure} modeled seasonal pressure · Scenario deadline {deadline:%b %d, %Y at %H:%M UTC} · "
                f"{distance_miles(origin, destination):,.0f} mi estimated between state reference points. "
                "Delay risk and duration are conditional on simulated delivery."
            )
            panels = st.columns(2)
            for panel, scenario_name, outcome in zip(panels, ("A", "B"), outcomes):
                panel.markdown(f"**Scenario {scenario_name} · {outcome['weather']}**")
                panel.metric("Simulated delivery duration", f"{outcome['days']:.1f} days")
                lower, upper = outcome["interval"]
                panel.metric("Simulated 90% interval", f"{lower:.1f}–{upper:.1f} days")
                panel.metric("Simulated deadline miss probability", f"{outcome['delay_risk']:.1%}")
            delta = outcomes[1]["days"] - outcomes[0]["days"]
            risk_delta = 100 * (outcomes[1]["delay_risk"] - outcomes[0]["delay_risk"])
            st.write(f"Scenario B vs. A · {delta:+.1f} simulated days · {risk_delta:+.1f} percentage points")
            st.caption("Interval coverage was measured under the simulator's original assumptions.")

    duration = report["objectives"]["duration"]
    delay = report["objectives"]["delay"]
    st.subheader("Normal vs. stress-test performance")
    st.table([
        {
            "Synthetic metric": "90% interval coverage",
            "Normal holdout": f"{duration['holdout']['interval_holdout_coverage']:.1%}",
            "Stress test": f"{duration['stress']['interval_holdout_coverage']:.1%}",
        },
        {
            "Synthetic metric": "Delay Brier score",
            "Normal holdout": f"{delay['holdout']['brier']:.3f}",
            "Stress test": f"{delay['stress']['brier']:.3f}",
        },
    ])
    st.caption(
        "Coverage is the share of simulated delivery times inside the prediction interval. "
        "The Brier score measures the average squared error of the deadline-miss probabilities. "
        "Lower Brier scores are better."
    )
    st.write(
        "Distribution shift occurs when conditions change from those the models learned from. "
        "The stress test used the same trained models and introduced stronger weather delays, "
        "more frequent disruptions, and a network-wide slowdown. Fewer deliveries fell inside "
        "the intervals, and the deadline-miss probabilities became less accurate. "
        "Both evaluations use synthetic shipments."
    )

    with st.expander("Evaluation on synthetic shipments"):
        st.caption("Evaluation uses a later simulated year held out from fitting and calibration.")
        st.table([
            {"Synthetic metric": "Duration MAE (days)", "Model": f"{duration['holdout']['mae_days']:.3f}",
             "Baseline": f"{duration['holdout']['baseline_mae_days']:.3f}"},
            {"Synthetic metric": "Duration RMSE (days)", "Model": f"{duration['holdout']['rmse_days']:.3f}",
             "Baseline": f"{duration['holdout']['baseline_rmse_days']:.3f}"},
            {"Synthetic metric": "Delay Brier score", "Model": f"{delay['holdout']['brier']:.3f}",
             "Baseline": f"{delay['holdout']['baseline_brier']:.3f}"},
            {"Synthetic metric": "Delay average precision", "Model": f"{delay['holdout']['average_precision']:.3f}",
             "Baseline": f"{delay['holdout']['baseline_average_precision']:.3f}"},
        ])
        st.markdown("**Important feature groups on the synthetic holdout**")
        st.caption("Increase in error when each group is shuffled. Related inputs share information.")
        st.table([
            {"Feature group": group, "Duration MAE increase": f"{increase:.3f}",
             "Delay Brier increase": f"{delay['importance'][group]:.3f}"}
            for group, increase in sorted(duration["importance"].items(), key=lambda pair: -pair[1])
        ])
        st.write(
            "The calendar assumes weekday service with Saturday service for USPS in the simulation. "
            "Federal holiday closures and late-year congestion are modeled assumptions. "
            "Weather labels represent controlled inputs known at simulated acceptance."
        )
