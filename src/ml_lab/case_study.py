"""Read-only traces from the reviewed public-profile models. No fitting or session writes."""
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from src.education.deadline import arrival_window, assess_deadline
from src.education.geography import resolve_state
from src.education.prediction import (
    DASHBOARD_WEATHER, evaluate_shipment, option_key, rank_options, service_name,
)
from src.us_prediction.train import targets
from src.us_simulation.simulator import (
    LOCATIONS, SERVICE_DAYS, SimulationConfig, generate, scenario, scenario_features,
)
from src.validation import validate_shipment

SERVICES = {service_name(*pair): pair for pair in SERVICE_DAYS}
DEFAULT = next(iter(SERVICES))


def example():
    today = date.today()
    ship = today + timedelta(days=(-today.weekday()) % 7)
    return dict(origin_zip="90210", destination_zip="80202", weight=8., length=14., width=10.,
                height=8., shipping_date=ship, deliver_by=ship + timedelta(days=8),
                mode="Personal", priority="Balanced")


@dataclass
class Trace:
    shipment: dict
    service: str
    weather: str
    origin: str
    destination: str
    options: list
    selected: dict
    ranked: list
    reason: str
    quotes: tuple

    @property
    def case(self):
        return self.selected["scenarios"][self.weather]

    @property
    def window(self):
        return arrival_window(self.shipment["shipping_date"], self.case["interval"])

    @property
    def deadline(self):
        return assess_deadline(self.window, self.shipment.get("deliver_by"))

    @property
    def leader(self):
        return service_name(*option_key(self.ranked[0])) if self.ranked else "No supported choice"

    def dashboard(self):
        return dict(shipment=self.shipment.copy(), origin=self.origin, destination=self.destination,
                    options=self.options, weather=self.weather, speed=None, selected=SERVICES[self.service])


def trace(models, parcel, service=DEFAULT, weather="Clear", quotes=(), confirmations=None):
    errors = validate_shipment(parcel)
    if errors:
        raise ValueError(errors[0])
    if weather not in DASHBOARD_WEATHER or service not in SERVICES:
        raise ValueError("Choose a supported service and synthetic weather scenario.")
    states = []
    for side in ("origin", "destination"):
        code = parcel[side + "_zip"]
        state = resolve_state(code, (confirmations or {}).get(code))
        if state not in LOCATIONS:
            raise ValueError(f"Choose a {side} ZIP that resolves to one supported state or use the example.")
        states.append(state)
    options = evaluate_shipment(models, parcel, *states)
    selected = next(o for o in options if option_key(o) == SERVICES[service])
    # The dashboard ranks the clear cases, even when a different weather overlay is shown.
    ranked, reason = rank_options(options, quotes, parcel, None)
    return Trace(parcel.copy(), service, weather, *states, options, selected, ranked, reason, tuple(quotes))


def inspect_fit(models, run):
    """Reconstruct the exact feature row, verify against the dashboard, and expose the fitted terms."""
    p = run.shipment
    row = scenario(*SERVICES[run.service], run.origin, run.destination,
                   date.fromisoformat(run.selected["proxy_date"]), p["weight"] * 16,
                   tuple(p[k] for k in ("length", "width", "height")), public_profile=True)
    exposure = pd.Series([run.weather])
    frame = pd.DataFrame([row])
    x = scenario_features(frame, "duration", exposure)
    risk_x = scenario_features(frame, "delay", exposure)
    pipeline, _, radius = models["duration"]
    transform, ridge = pipeline.steps[0][1], pipeline.steps[-1][1]
    encoded = transform.transform(x)
    values = (encoded.toarray() if hasattr(encoded, "toarray") else encoded).ravel()
    terms = pd.DataFrame({"Feature": transform.get_feature_names_out(), "Transformed": values,
                          "Coefficient": ridge.coef_, "Days": values * ridge.coef_})
    total = float(ridge.intercept_ + terms.Days.sum())
    score_model, calibrator, _ = models["delay"]
    score = score_model.decision_function(risk_x).reshape(-1, 1)
    probability = calibrator.predict_proba(score)[0, 1]
    if not (np.isclose(max(0., total), run.case["days"], atol=1e-10, rtol=0)
            and np.isclose(probability, run.case["delay_risk"], atol=1e-10, rtol=0)):
        raise ValueError("The inspected model and dashboard results disagree. Trace withheld.")
    numeric = transform.named_transformers_["numeric"]
    scale = numeric[-1]
    stats = pd.DataFrame({"Input": numeric.feature_names_in_, "Median": numeric[0].statistics_,
                          "Mean": scale.mean_, "Scale": scale.scale_})
    return dict(features=risk_x.iloc[0].to_dict(), row=row, terms=terms, stats=stats, raw_days=total,
                intercept=float(ridge.intercept_), margin=radius, alpha=ridge.alpha, score=float(score[0, 0]),
                raw_probability=float(score_model.predict_proba(risk_x)[0, 1]),
                slope=float(calibrator.coef_[0, 0]), offset=float(calibrator.intercept_[0]))


def preview(config):
    """Replay a short prefix of the public-profile generator without touching the academic data."""
    rows, weather = generate(SimulationConfig(**(config | {"rows_per_period": 100})), years=(2022,))
    rows["weather_scenario"] = rows.shipment_id.map(weather)
    rows["duration_days"] = targets(rows, "duration")
    rows["deadline_missed"] = targets(rows, "delay").where(rows.delivered_at.notna())
    return rows.drop(columns=["shipment_id", "origin_country", "destination_country", "promise_recorded_at"])


def comparison(report):
    d = report["objectives"]["duration"]
    fit = d["holdout"]
    forest = d["other_duration_model"]
    selection = report["selection_mae_days"]
    return pd.DataFrame([
        ("Ridge", selection["ridge"], fit["mae_days"], fit["rmse_days"]),
        ("Random forest", selection["random_forest"], forest["mae_days"], forest["rmse_days"]),
        ("Training median", None, fit["baseline_mae_days"], fit["baseline_rmse_days"]),
    ], columns=["Model", "Selection MAE", "Holdout MAE", "Holdout RMSE"]).set_index("Model")


def reduction(table, metric, reference):
    return 1 - table.loc["Ridge", metric] / table.loc[reference, metric]
