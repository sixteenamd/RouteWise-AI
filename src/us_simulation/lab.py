"""Inference for the fixed, bundled synthetic demonstration."""

import json
from hashlib import sha256
from pathlib import Path

import pandas as pd
import skops.io

from src.education.public_data import REFERENCES
from src.us_simulation.simulator import WEATHER, predictions, scenario, scenario_features

BUNDLE = Path(__file__).resolve().parents[2] / "models" / "us_simulation"
MANIFEST_DIGEST = "e44cba129bfb6c221a18e017be47c48f03697f8f15d6835d664606e2c63e3229"
PUBLIC_MANIFEST_DIGEST = "755643bc2107cb29f070201f6e045701f4a33bf68d69a34557189d52d49268a5"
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
