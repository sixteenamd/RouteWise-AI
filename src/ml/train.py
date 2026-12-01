"""Run a fixed, forward-only Olist experiment and save a local model bundle."""

import argparse
import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    average_precision_score, brier_score_loss, mean_absolute_error,
    median_absolute_error, roc_auc_score, root_mean_squared_error,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.ml.olist import CATEGORICAL, FEATURES, NUMERIC, load_orders

VALIDATION_START = "2018-04-01"
VALIDATION_END = "2018-06-01"
HOLDOUT_START = "2018-07-01"
HOLDOUT_END = "2018-09-01"
OBSERVATION_END = "2018-10-18"


def chronological_split(orders, target):
    labeled = orders.dropna(subset=[target])
    purchase, observed = labeled["purchase_at"], labeled["label_at"]
    train = labeled.loc[purchase.lt(VALIDATION_START) & observed.lt(VALIDATION_START)]
    validation = labeled.loc[
        purchase.ge(VALIDATION_START) & purchase.lt(VALIDATION_END)
        & observed.lt(HOLDOUT_START)
    ]
    holdout = labeled.loc[
        purchase.ge(HOLDOUT_START) & purchase.lt(HOLDOUT_END) & observed.lt(OBSERVATION_END)
    ]
    return train, validation, holdout


def pipeline(model):
    features = ColumnTransformer([
        ("numeric", make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                                  StandardScaler()), NUMERIC),
        ("categorical", make_pipeline(SimpleImputer(strategy="most_frequent"),
                                      OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
         CATEGORICAL),
    ])
    return make_pipeline(features, model)


def score(model, frame, target):
    actual = frame[target].astype(float)
    if target == "late":
        predicted = model.predict_proba(frame[FEATURES])[:, 1]
        return {
            "average_precision": average_precision_score(actual, predicted),
            "roc_auc": roc_auc_score(actual, predicted),
            "brier": brier_score_loss(actual, predicted),
        }

    predicted = model.predict(frame[FEATURES])
    return {
        "mae_days": mean_absolute_error(actual, predicted),
        "median_absolute_error_days": median_absolute_error(actual, predicted),
        "rmse_days": root_mean_squared_error(actual, predicted),
    }


def train_models(orders):
    experiments = {
        "late": ("average_precision", True, {
            "prior": DummyClassifier(strategy="prior"),
            "logistic": LogisticRegression(max_iter=500),
            "hist_gradient_boosting": HistGradientBoostingClassifier(
                max_iter=120, early_stopping=False, random_state=42
            ),
        }),
        "duration_days": ("mae_days", False, {
            "median": DummyRegressor(strategy="median"),
            "ridge": Ridge(alpha=10),
            "hist_gradient_boosting": HistGradientBoostingRegressor(
                loss="absolute_error", max_iter=120, early_stopping=False, random_state=42
            ),
        }),
    }
    results, selected = {}, {}
    for target, (metric, maximize, estimators) in experiments.items():
        train, validation, holdout = chronological_split(orders, target)
        if min(len(train), len(validation), len(holdout)) == 0:
            raise ValueError(f"Empty chronological split for {target}. Check the Olist source.")
        models = {
            name: pipeline(estimator).fit(train[FEATURES], train[target].astype(float))
            for name, estimator in estimators.items()
        }
        validation_metrics = {
            name: score(model, validation, target) for name, model in models.items()
        }
        choose = max if maximize else min
        winner = choose(validation_metrics, key=lambda name: validation_metrics[name][metric])
        baseline = next(iter(models))
        selected[target] = models[winner]
        results[target] = {
            "selected": winner,
            "counts": {"train": len(train), "validation": len(validation), "holdout": len(holdout)},
            "validation": validation_metrics,
            "holdout": {
                name: score(models[name], holdout, target)
                for name in dict.fromkeys((baseline, winner))
            },
        }
        if target == "late":
            results[target]["holdout_prevalence"] = float(holdout[target].mean())
    return selected, results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--olist-zip", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    models, results = train_models(load_orders(args.olist_zip))
    args.output.mkdir(parents=True, exist_ok=True)
    joblib.dump(models, args.output / "olist-models.joblib")
    report = json.dumps(results, indent=2, allow_nan=False)
    (args.output / "metrics.json").write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
