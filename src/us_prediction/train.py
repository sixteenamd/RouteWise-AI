"""Chronological, offline fitting and evaluation for authorized parcel exports."""

import math

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import average_precision_score, brier_score_loss, mean_absolute_error
from sklearn.metrics import root_mean_squared_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.us_prediction.ingest import MEASURES, parse_timestamp
from src.us_prediction.weather import WEATHER_FEATURES, weather_features

LANE = ["carrier", "service", "origin_region", "destination_region"]
CALENDAR = ["acceptance_weekday", "acceptance_month"]
MIN_ROWS = 100
MIN_CLASS = 20
MIN_SUBGROUP = 30
ALPHA = 0.10


def as_utc(value):
    timestamp = parse_timestamp(pd.Series([value])).iloc[0]
    if pd.isna(timestamp):
        raise ValueError("Use an ISO timestamp with an explicit offset for each cutoff.")
    return timestamp


def cohort_windows(shipments, calibration_start, holdout_start, holdout_end, observed_through):
    if not calibration_start < holdout_start < holdout_end <= observed_through:
        raise ValueError("Cutoffs must be ordered: calibration, holdout, holdout end, observation end.")
    at = shipments.accepted_at
    return (
        (at.lt(calibration_start), calibration_start),
        (at.ge(calibration_start) & at.lt(holdout_start), holdout_start),
        (at.ge(holdout_start) & at.lt(holdout_end), observed_through),
    )



def chronological_cohorts(shipments, calibration_start, holdout_start, holdout_end, observed_through):
    windows = cohort_windows(shipments, calibration_start, holdout_start, holdout_end, observed_through)
    return tuple(
        shipments.loc[mask & shipments.observed_at.le(cutoff) & shipments.status.eq("delivered")].copy()
        for mask, cutoff in windows
    )


def cohort_audit(shipments, **cutoffs):
    diagnostics = {}
    for name, (mask, cutoff) in zip(("fit", "calibration", "holdout"),
                                   cohort_windows(shipments, **cutoffs)):
        group = shipments.loc[mask]
        observed = group.loc[group.observed_at.le(cutoff)]
        diagnostics[name] = {
            "enrolled": len(group),
            "status_known_by_cutoff": observed.status.value_counts().to_dict(),
            "outcome_or_status_only_known_later": len(group) - len(observed),
            "delivered_with_original_deadline": int(
                (observed.status.eq("delivered") & observed.promised_at.notna()).sum()
            ),
        }
    return diagnostics


def targets(frame, objective):
    if objective == "delay":
        return frame.delivered_at.gt(frame.promised_at).astype(int)
    if objective == "duration":
        return (frame.delivered_at - frame.accepted_at).dt.total_seconds() / 86400
    raise ValueError("Unsupported prediction objective.")


def features(frame, objective, archive=None):
    result = frame[LANE + list(MEASURES)].copy()
    result["acceptance_weekday"] = frame.accepted_at.dt.dayofweek
    result["acceptance_month"] = frame.accepted_at.dt.month
    if objective == "delay":
        result["promise_hours"] = (frame.promised_at - frame.accepted_at).dt.total_seconds() / 3600
    if archive is not None:
        result = result.join(weather_features(frame, archive))
    return result


def build_pipeline(columns, estimator):
    categorical = LANE + CALENDAR
    numeric = sorted(set(columns) - set(categorical))
    return make_pipeline(
        ColumnTransformer([
            ("categorical", OneHotEncoder(handle_unknown="ignore"), categorical),
            ("numeric", make_pipeline(SimpleImputer(strategy="median", add_indicator=True,
                                                    keep_empty_features=True),
                                      StandardScaler()), numeric),
        ]),
        estimator,
    )


def calibration_checks(actual, probabilities):
    buckets = pd.cut(probabilities, np.linspace(0, 1, 6), include_lowest=True, labels=False)
    checks = []
    for bucket in range(5):
        mask = buckets == bucket
        if mask.sum() >= MIN_SUBGROUP:
            checks.append({
                "range": [bucket / 5, (bucket + 1) / 5],
                "count": int(mask.sum()), "mean_probability": float(probabilities[mask].mean()),
                "observed_frequency": float(actual[mask].mean()),
            })
    return checks


def evaluate(actual, predicted, baseline, objective):
    if objective == "duration":
        return {
            "mae_days": mean_absolute_error(actual, predicted),
            "rmse_days": root_mean_squared_error(actual, predicted),
            "baseline_mae_days": mean_absolute_error(actual, baseline),
            "baseline_rmse_days": root_mean_squared_error(actual, baseline),
        }
    both_classes = actual.nunique() == 2
    return {
        "brier": brier_score_loss(actual, predicted),
        "baseline_brier": brier_score_loss(actual, baseline),
        "average_precision": average_precision_score(actual, predicted) if both_classes else None,
        "baseline_average_precision": average_precision_score(actual, baseline) if both_classes else None,
        "positive_count": int(actual.sum()),
        "calibration": calibration_checks(actual, predicted),
    }


def interval_radius(actual, predictions):
    errors = np.sort(np.abs(actual - predictions))
    rank = math.ceil((len(errors) + 1) * (1 - ALPHA))
    return float(errors[rank - 1]) if len(errors) >= MIN_ROWS and rank <= len(errors) else None


def supported_lanes(train, holdout, objective):
    fit_counts = train.groupby(LANE).size().to_dict()
    supported = []
    for lane, final in holdout.groupby(LANE):
        if len(final) < MIN_SUBGROUP or fit_counts.get(lane, 0) < MIN_SUBGROUP:
            continue
        lane_train = train.loc[train[LANE].eq(lane).all(axis=1)]
        if objective == "delay" and (
            targets(lane_train, objective).value_counts().reindex([0, 1], fill_value=0).min() < MIN_CLASS
            or targets(final, objective).value_counts().reindex([0, 1], fill_value=0).min() < MIN_CLASS
        ):
            continue
        supported.append(list(lane))
    return supported


def feature_support(fit, final):
    support = {}
    for field in fit.columns.difference(LANE + CALENDAR):
        earlier = fit[field].dropna()
        later = final[field].dropna()
        limits = None
        if len(earlier) >= MIN_SUBGROUP and len(later) >= MIN_SUBGROUP:
            low, high = max(earlier.min(), later.min()), min(earlier.max(), later.max())
            if low <= high:
                limits = [float(low), float(high)]
        support[field] = {
            "range": limits,
            "missing": bool(fit[field].isna().sum() >= MIN_SUBGROUP
                            and final[field].isna().sum() >= MIN_SUBGROUP),
        }
    for field in CALENDAR:
        support[field] = sorted(set(fit[field]) & set(final[field]))
    return support


def fit_objective(cohorts, objective, archive=None, *, feature_builder=features, regressor=None):
    if objective == "delay":
        cohorts = tuple(frame.loc[frame.promised_at.notna()] for frame in cohorts)
    fit, calibration, final = cohorts
    counts = list(map(len, cohorts))
    report = {"rows": dict(zip(("fit", "calibration", "holdout"), counts))}
    if min(counts) < MIN_ROWS:
        return None, dict(report, unavailable="Insufficient eligible rows in at least one period.")
    y_fit, y_cal, y_final = (targets(frame, objective) for frame in cohorts)
    if objective == "delay" and any(
        y.value_counts().reindex([0, 1], fill_value=0).min() < MIN_CLASS
        for y in (y_fit, y_cal, y_final)
    ):
        return None, dict(report, unavailable="Insufficient late or on-time cases in at least one period.")

    x_fit, x_cal, x_final = (feature_builder(frame, objective, archive) for frame in cohorts)
    baseline_value = y_fit.mean() if objective == "delay" else y_fit.median()
    baseline = np.full(len(final), baseline_value)
    calibrator = None
    radius = None
    if objective == "delay":
        model = build_pipeline(x_fit.columns, LogisticRegression(max_iter=1000)).fit(x_fit, y_fit)
        calibrator = LogisticRegression().fit(model.decision_function(x_cal).reshape(-1, 1), y_cal)
        predicted = calibrator.predict_proba(model.decision_function(x_final).reshape(-1, 1))[:, 1]
        raw = model.predict_proba(x_final)[:, 1]
        persistence = {"uncalibrated_brier": brier_score_loss(y_final, raw)}
    else:
        if regressor is None:
            regressor = Ridge(alpha=10, solver="lsqr")
        model = build_pipeline(x_fit.columns, regressor).fit(x_fit, y_fit)
        predicted = np.maximum(0, model.predict(x_final))
        radius = interval_radius(y_cal, np.maximum(0, model.predict(x_cal)))
        persistence = {
            "interval_nominal_coverage": 1 - ALPHA,
            "interval_holdout_coverage": float((np.abs(y_final - predicted) <= radius).mean()),
        }

    report.update(persistence)
    if objective == "delay":
        # Fixed thresholds keep evaluation reproducible without releasing shipment-level scores.
        report["precision_recall"] = []
        for threshold in (0.05, 0.1, 0.2, 0.4, 0.6, 0.8):
            selected = predicted >= threshold
            if selected.sum() >= MIN_SUBGROUP:
                true_positives = int(y_final.iloc[selected].sum())
                report["precision_recall"].append({
                    "threshold": threshold, "precision": true_positives / int(selected.sum()),
                    "recall": true_positives / int(y_final.sum()),
                })
    report["holdout"] = evaluate(y_final, predicted, baseline, objective)
    slices = []
    for field in ("carrier", "service", "origin_region", "destination_region", "acceptance_month"):
        for value in x_final[field].unique():
            mask = x_final[field].eq(value).to_numpy(dtype=bool)
            if mask.sum() >= MIN_SUBGROUP:
                slices.append({"field": field, "value": str(value), "rows": int(mask.sum()),
                               **evaluate(y_final.iloc[mask], predicted[mask], baseline[mask], objective)})
    report["subgroups"] = slices
    report["weather_missing"] = {
        field: [int(frame[field].isna().sum()) for frame in (x_fit, x_cal, x_final)]
        for field in WEATHER_FEATURES if field in x_fit
    }
    coverage = {"lanes": supported_lanes(fit, final, objective),
                "features": feature_support(x_fit, x_final)}
    return (model, calibrator, radius, coverage), report
