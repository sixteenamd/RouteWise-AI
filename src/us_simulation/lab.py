"""Inference for the fixed, bundled synthetic demonstration."""

import json
from hashlib import sha256
from math import isfinite
from pathlib import Path

import pandas as pd
import skops.io
from sklearn.ensemble import RandomForestRegressor
from sklearn.pipeline import Pipeline
from sklearn.utils.validation import check_is_fitted

from src.education.public_data import REFERENCES
from src.us_simulation.simulator import WEATHER, predictions, scenario, scenario_features

BUNDLE = Path(__file__).resolve().parents[2] / "models" / "us_simulation"
MANIFEST_DIGEST = "e44cba129bfb6c221a18e017be47c48f03697f8f15d6835d664606e2c63e3229"
PUBLIC_MANIFEST_DIGEST = "755643bc2107cb29f070201f6e045701f4a33bf68d69a34557189d52d49268a5"
FOREST_BUNDLE = BUNDLE.with_name("us_simulation_public_forest")
FOREST_MANIFEST_DIGEST = "5515187ad7bc3563d2da69ecd6034dc34f7d94fa560c3011504a57d000cb0789"
TRUSTED_TYPES = ("numpy.dtype",)


def load_simulation():
    return load_bundle(BUNDLE, MANIFEST_DIGEST)


def load_public_simulation():
    return load_bundle(BUNDLE.with_name("us_simulation_public"), PUBLIC_MANIFEST_DIGEST)


def load_public_report():
    """Read the reviewed evaluation even if the estimator is unavailable."""
    return load_report(BUNDLE.with_name("us_simulation_public"), PUBLIC_MANIFEST_DIGEST)


def load_report(directory, digest):
    payload = (directory / "results.json").read_bytes()
    if sha256(payload).hexdigest() != digest:
        raise ValueError("Synthetic simulation manifest checksum mismatch.")
    report = json.loads(payload)
    if report.get("kind") != "synthetic_us_parcel_simulation" or report.get("schema_version") != 1:
        raise ValueError("Unexpected simulation bundle.")
    if report.get("config", {}).get("public_profile"):
        if sha256((REFERENCES / "shipping_v1.json").read_bytes()).hexdigest() != report.get("reference_sha256"):
            raise ValueError("Public data reference checksum mismatch.")
    return report


def load_bundle(directory, digest):
    report = load_report(directory, digest)
    models = (directory / "models.skops").read_bytes()
    if sha256(models).hexdigest() != report["models_sha256"]:
        raise ValueError("Synthetic simulation model checksum mismatch.")
    return skops.io.loads(models, trusted=list(TRUSTED_TYPES)), report


def load_public_forest_report():
    """Verify the forest's evaluation metadata without loading its estimator."""
    manifest = (FOREST_BUNDLE / "results.json").read_bytes()
    if sha256(manifest).hexdigest() != FOREST_MANIFEST_DIGEST:
        raise ValueError("Exploratory forest manifest checksum mismatch.")
    report = json.loads(manifest)
    public_report = load_public_report()
    if (report.get("kind") != "synthetic_us_parcel_duration_exploration" or report.get("schema_version") != 1
            or report.get("duration_model") != "random_forest"
            or report.get("parent_manifest_sha256") != PUBLIC_MANIFEST_DIGEST
            or report.get("reference_sha256") != public_report["reference_sha256"]):
        raise ValueError("Unexpected exploratory forest bundle.")
    radius = report.get("interval_radius_days")
    if type(radius) not in (int, float) or not isfinite(radius) or radius < 0:
        raise ValueError("Invalid exploratory forest interval calibration.")
    return report


def load_public_forest():
    """Load the pinned duration-only explorer with the same restricted Skops trust list."""
    report = load_public_forest_report()
    payload = (FOREST_BUNDLE / "model.skops").read_bytes()
    if sha256(payload).hexdigest() != report.get("model_sha256"):
        raise ValueError("Exploratory forest model checksum mismatch.")
    pipeline = skops.io.loads(payload, trusted=list(TRUSTED_TYPES))
    if (not isinstance(pipeline, Pipeline) or not pipeline.steps
            or not isinstance(pipeline.steps[-1][1], RandomForestRegressor)):
        raise ValueError("Expected a fitted random forest duration pipeline.")
    check_is_fitted(pipeline.steps[-1][1])
    return (pipeline, None, report["interval_radius_days"]), report


def predict_duration_scenario(trained, carrier, service, origin, destination, day, weight, dimensions, weather):
    """Run the exploratory duration estimator on the dashboard's public-profile features."""
    record = scenario(carrier, service, origin, destination, day, weight, dimensions, public_profile=True)
    frame = scenario_features(pd.DataFrame([record]), "duration", pd.Series([weather]))
    days = float(predictions(trained, frame, "duration")[0])
    radius = trained[2]
    return {"days": days, "interval": (max(0.0, days - radius), days + radius)}


def predict_scenario(models, carrier, service, origin, destination, day, weight, dimensions,
                     weather_cases, *, public_profile=False):
    if not weather_cases or any(weather not in WEATHER for weather in weather_cases):
        raise ValueError("Choose recognized simulation weather.")
    shipment = scenario(carrier, service, origin, destination, day, weight, dimensions,
                        public_profile=public_profile)
    frame = pd.DataFrame([shipment] * len(weather_cases))
    exposure = pd.Series(weather_cases)
    duration = predictions(models["duration"], scenario_features(frame, "duration", exposure), "duration")
    delay = predictions(models["delay"], scenario_features(frame, "delay", exposure), "delay")
    radius = models["duration"][2]
    results = [
        {"weather": weather, "days": float(days),
         "interval": (max(0.0, float(days) - radius), float(days) + radius),
         "delay_risk": float(probability)}
        for weather, days, probability in zip(weather_cases, duration, delay)
    ]
    return shipment["promised_at"], results
