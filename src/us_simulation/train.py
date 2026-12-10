"""Reproduce the synthetic lab bundle. Run offline with python -m src.us_simulation.train."""

import argparse
import json
from dataclasses import asdict, replace
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

import numpy as np
import skops.io
from sklearn.ensemble import RandomForestRegressor

from src.us_prediction.ingest import validate_shipments
from src.us_prediction.train import ALPHA, as_utc, chronological_cohorts, evaluate, fit_objective, targets
from src.us_simulation.simulator import (
    PERIODS, WEATHER_COLUMNS, SimulationConfig, generate, predictions, scenario_features,
)

DURATION_CANDIDATES = ("ridge", "random_forest")
GROUPS = {
    "Carrier and service": ["carrier", "service"],
    "Geography, distance and planned delivery": [
        "origin_region", "destination_region", "distance_miles", "planned_calendar_days",
        "promise_hours",
    ],
    "Season and calendar": ["acceptance_weekday", "acceptance_month", "holiday_pressure"],
    "Package size and weight": ["weight_oz", "length_in", "width_in", "height_in"],
    "Weather scenario": list(WEATHER_COLUMNS),
}


def parcel_cohorts(records):
    fit, calibration, later = chronological_cohorts(
        records, *[as_utc(f"{year}-01-01T00:00Z") for year in (2023, 2024, 2026, 2026)],
    )
    selection = later.loc[later.accepted_at.dt.year.eq(2024)
                          & later.observed_at.lt(as_utc("2025-01-01T00:00Z"))]
    return fit, calibration, selection, later.loc[later.accepted_at.dt.year.eq(2025)]


def fit(windows, objective, weather, candidate=None):
    regressor = None
    if candidate == "random_forest":
        regressor = RandomForestRegressor(n_estimators=40, max_depth=6, min_samples_leaf=25,
                                          random_state=4219, n_jobs=1)
    trained, report = fit_objective(windows, objective, weather, feature_builder=scenario_features,
                                   regressor=regressor)
    if trained is None:
        raise ValueError(f"Synthetic sample cannot train {objective}. {report['unavailable']}")
    return trained[:3], report


def metrics_on(trained, x, actual, baseline, objective):
    predicted = predictions(trained, x, objective)
    report = evaluate(actual, predicted, np.full(len(x), baseline), objective)
    if objective == "duration":
        radius = trained[2]
        report["interval_holdout_coverage"] = float((np.abs(actual - predicted) <= radius).mean())
    return report


def importance(trained, x, actual, baseline, objective):
    metric = "mae_days" if objective == "duration" else "brier"
    initial = metrics_on(trained, x, actual, baseline, objective)[metric]
    ordering = np.random.default_rng(732).permutation(len(x))
    scores = {}
    for group, fields in GROUPS.items():
        columns = [field for field in fields if field in x]
        shuffled = x.copy()
        shuffled[columns] = x.iloc[ordering][columns].to_numpy()
        scores[group] = float(metrics_on(trained, shuffled, actual, baseline, objective)[metric] - initial)
    return scores


def create_bundle(output, config):
    raw, weather = generate(config)
    records, audit = validate_shipments(raw)
    if audit["accepted_rows"] != len(raw):
        raise ValueError("Synthetic records did not pass the existing parcel intake.")
    training, calibration, selection, holdout = parcel_cohorts(records)
    earlier = (training, calibration, selection)
    final = (training, calibration, holdout)
    candidate_mae = {}
    for candidate in DURATION_CANDIDATES:
        _, result = fit(earlier, "duration", weather, candidate)
        candidate_mae[candidate] = result["holdout"]["mae_days"]
    chosen = min(candidate_mae, key=candidate_mae.get)

    # This distribution shifts latent handling times and intensifies weather and disruptions.
    shift = replace(config, seed=config.seed + 1, weather_scale=1.8,
                    fixed_slowdown_days=1.4, disruption_probability=0.24)
    stress_raw, stress_weather = generate(shift, years=(PERIODS[-1],))
    stress, stress_audit = validate_shipments(stress_raw)
    if stress_audit["accepted_rows"] != len(stress_raw):
        raise ValueError("Stress scenarios did not pass the existing parcel intake.")
    stress = stress.loc[stress.status.eq("delivered")
                        & stress.observed_at.le(as_utc("2026-01-01T00:00Z"))]
    report = {
        "schema_version": 1, "kind": "synthetic_us_parcel_simulation",
        "config": asdict(config), "stress_config": asdict(shift), "intake": audit,
        "stress_intake": stress_audit, "selection_mae_days": candidate_mae,
        "duration_model": chosen, "objectives": {},
    }
    models = {}
    legacy = None
    if config.public_profile:
        from src.education.public_data import REFERENCES
        from src.us_simulation.lab import load_simulation

        legacy, prior_report = load_simulation()
        report["legacy_duration_model"] = prior_report["duration_model"]
        report["reference_sha256"] = sha256((REFERENCES / "shipping_v1.json").read_bytes()).hexdigest()
    for objective in ("duration", "delay"):
        candidate = chosen if objective == "duration" else None
        model, scored = fit(final, objective, weather, candidate)
        _, ablation = fit(final, objective, None, candidate)
        actual = targets(holdout, objective)
        base = targets(training, objective)
        baseline = base.median() if objective == "duration" else base.mean()
        x_final = scenario_features(holdout, objective, weather)
        reference = {
            "holdout": scored["holdout"], "rows": scored["rows"],
            "without_weather": ablation["holdout"],
            "importance": importance(model, x_final, actual, baseline, objective),
            "stress": metrics_on(model, scenario_features(stress, objective, stress_weather),
                                 targets(stress, objective), baseline, objective),
        }
        if objective == "duration":
            for source, key in ((scored, "holdout"), (ablation, "without_weather")):
                reference[key]["interval_holdout_coverage"] = source["interval_holdout_coverage"]
            other = next(name for name in DURATION_CANDIDATES if name != chosen)
            _, alternative = fit(final, objective, weather, other)
            reference["other_duration_model"] = {"name": other, **alternative["holdout"]}
        else:
            reference["uncalibrated_brier"] = scored["uncalibrated_brier"]
            reference["precision_recall"] = scored["precision_recall"]
        if legacy is not None:
            reference["legacy_on_same_cohorts"] = {
                "holdout": metrics_on(legacy[objective], x_final, actual, baseline, objective),
                "stress": metrics_on(legacy[objective], scenario_features(stress, objective, stress_weather),
                                     targets(stress, objective), baseline, objective),
            }
        report["objectives"][objective] = reference
        models[objective] = model

    output.mkdir(parents=True, exist_ok=True)
    payload = skops.io.dumps(models)
    report["models_sha256"] = sha256(payload).hexdigest()
    manifest = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode()
    (output / "models.skops").write_bytes(payload)
    (output / "results.json").write_bytes(manifest)
    print(f"Synthetic report SHA-256 {sha256(manifest).hexdigest()}")
    print(f"Skops types for review {skops.io.get_untrusted_types(data=payload)}")


def create_forest_bundle(output):
    """Reproduce the published challenger as a separate, duration-only artifact."""
    from src.us_simulation.lab import PUBLIC_MANIFEST_DIGEST, load_public_report

    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose an empty directory for the exploratory forest artifact.")

    published = load_public_report()
    raw, weather = generate(SimulationConfig(**published["config"]))
    records, audit = validate_shipments(raw)
    if audit != published["intake"]:
        raise ValueError("Reproduced synthetic intake differs from the reviewed public-profile intake.")
    training, calibration, selection, holdout = parcel_cohorts(records)
    _, selected = fit((training, calibration, selection), "duration", weather, "random_forest")
    trained, final = fit((training, calibration, holdout), "duration", weather, "random_forest")
    pipeline, _, radius = trained

    raw_stress, stress_weather = generate(SimulationConfig(**published["stress_config"]), years=(PERIODS[-1],))
    stress, stress_audit = validate_shipments(raw_stress)
    if stress_audit != published["stress_intake"]:
        raise ValueError("Reproduced synthetic stress intake differs from the reviewed public-profile intake.")
    stress = stress.loc[stress.status.eq("delivered") & stress.observed_at.le(as_utc("2026-01-01T00:00Z"))]
    stress_metrics = metrics_on(trained, scenario_features(stress, "duration", stress_weather),
                                targets(stress, "duration"), targets(training, "duration").median(), "duration")

    selection_mae = selected["holdout"]["mae_days"]
    historical = published["objectives"]["duration"]["other_duration_model"]
    payload = skops.io.dumps(pipeline)
    report = {
        "schema_version": 1,
        "kind": "synthetic_us_parcel_duration_exploration",
        "duration_model": "random_forest",
        "parent_manifest_sha256": PUBLIC_MANIFEST_DIGEST,
        "reference_sha256": published["reference_sha256"],
        "config": published["config"],
        "stress_config": published["stress_config"],
        "cohort_years": {"fit": 2022, "calibration": 2023, "selection": 2024, "holdout": 2025},
        "rows": final["rows"] | {"selection": selected["rows"]["holdout"], "stress": len(stress)},
        "estimator_settings": pipeline.steps[-1][1].get_params(),
        "library_versions": {name: version(name) for name in ("scikit-learn", "numpy", "pandas", "skops")},
        "interval_nominal_coverage": 1 - ALPHA,
        "interval_radius_days": radius,
        "selection_mae_days": selection_mae,
        "holdout": final["holdout"] | {"interval_holdout_coverage": final["interval_holdout_coverage"]},
        "stress": stress_metrics,
        "delta_from_published_days": {
            "selection_mae": selection_mae - published["selection_mae_days"]["random_forest"],
            "holdout_mae": final["holdout"]["mae_days"] - historical["mae_days"],
            "holdout_rmse": final["holdout"]["rmse_days"] - historical["rmse_days"],
        },
        "model_sha256": sha256(payload).hexdigest(),
    }
    output.mkdir(parents=True, exist_ok=True)
    manifest = (json.dumps(report, indent=2, allow_nan=False) + "\n").encode()
    (output / "model.skops").write_bytes(payload)
    (output / "results.json").write_bytes(manifest)
    print(f"Exploratory forest manifest SHA-256 {sha256(manifest).hexdigest()}")
    print(f"Skops types for review {skops.io.get_untrusted_types(data=payload)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--config", type=Path, help="Optional local JSON overrides for SimulationConfig.")
    parser.add_argument("--public-profile", action="store_true", help="Use the pinned public reference inputs.")
    parser.add_argument("--random-forest-artifact", action="store_true",
                        help="Reproduce the reviewed public-profile challenger in a separate directory.")
    args = parser.parse_args()
    if args.random_forest_artifact:
        if args.config or args.public_profile:
            parser.error("--random-forest-artifact already uses the pinned public-profile settings.")
        create_forest_bundle(args.output)
        return
    settings = json.loads(args.config.read_text()) if args.config else {}
    if args.public_profile:
        settings["public_profile"] = True
    create_bundle(args.output, SimulationConfig(**settings))


if __name__ == "__main__":
    main()
