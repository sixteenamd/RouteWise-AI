"""Versioned local artifacts loaded only with an independently reviewed manifest."""

import hashlib
import json
from pathlib import Path

import pandas as pd
import sklearn
import skops.io
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import Pipeline

from src.us_prediction.ingest import OPTIONAL, REQUIRED, validate_shipments
from src.us_prediction.train import LANE, as_utc, features
from src.us_prediction.weather import load_archive

VERSION = 1


def save_candidate(output, objective, result, provenance):
    model, calibrator, radius, coverage = result
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    data = skops.io.dumps({"model": model, "calibrator": calibrator})
    manifest = {
        "version": VERSION, "objective": objective, "sklearn": sklearn.__version__,
        "sha256": hashlib.sha256(data).hexdigest(), "reviewed_for_inference": False,
        "radius_days": radius, "coverage": coverage, **provenance,
    }
    (output / f"{objective}.skops").write_bytes(data)
    (output / f"{objective}.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n")


def load_reviewed(path, manifest, *, trusted_manifest_sha256):
    manifest_bytes = Path(manifest).read_bytes()
    if hashlib.sha256(manifest_bytes).hexdigest() != trusted_manifest_sha256:
        raise ValueError("Model manifest does not match the reviewed digest.")
    settings = json.loads(manifest_bytes)
    if (
        settings.get("version") != VERSION or settings.get("sklearn") != sklearn.__version__
        or settings.get("reviewed_for_inference") is not True
        or settings.get("objective") not in ("duration", "delay")
    ):
        raise ValueError("A compatible, reviewed artifact is required.")
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != settings.get("sha256"):
        raise ValueError("Model artifact does not match the reviewed manifest.")
    model = skops.io.loads(data, trusted=["numpy.dtype"])
    if type(model.get("model")) is not Pipeline:
        raise ValueError("Unexpected prediction pipeline.")
    estimator = model["model"].steps[-1][1]
    if settings["objective"] == "delay":
        valid = type(estimator) is LogisticRegression and type(model.get("calibrator")) is LogisticRegression
    else:
        valid = type(estimator) is Ridge and model.get("calibrator") is None
    if not valid:
        raise ValueError("Unexpected model contents.")
    return model, settings


def predict_reviewed(model, settings, shipment, *, weather_path=None):
    """Return a single result for a supported acceptance-time shipment."""
    if settings.get("reviewed_for_inference") is not True:
        raise ValueError("Review the artifact before using it for inference.")
    forbidden = {"delivered_at", "observed_at", "status", "shipment_id"}
    if forbidden & shipment.keys() or shipment.keys() - set(REQUIRED + OPTIONAL):
        raise ValueError("Provide acceptance-time shipment inputs only.")
    raw = pd.DataFrame([dict(shipment, shipment_id="00000000-0000-4000-8000-000000000000",
                             status="censored", observed_at=shipment.get("accepted_at"))])
    frame, _ = validate_shipments(raw)
    if frame.empty or (settings["objective"] == "delay" and frame.promised_at.isna().any()):
        raise ValueError("Invalid shipment or missing original deadline.")
    cutoff = frame.accepted_at.iloc[0]
    coverage = settings["coverage"]
    if (
        frame[LANE].iloc[0].tolist() not in coverage["lanes"]
        or not as_utc(settings["holdout_start"]) <= cutoff < as_utc(settings["holdout_end"])
    ):
        raise ValueError("Shipment is outside validated coverage.")

    archive = None
    if settings["weather_sha256"] is not None:
        if weather_path is None:
            raise ValueError("The reviewed NOAA archive is required.")
        archive, digest = load_archive(weather_path)
        if digest != settings["weather_sha256"]:
            raise ValueError("Weather archive does not match the reviewed artifact.")
    x = features(frame, settings["objective"], archive)
    for field, support in coverage["features"].items():
        value = x[field].iloc[0]
        if isinstance(support, list):
            allowed = value in support
        elif pd.isna(value):
            allowed = support["missing"]
        else:
            bounds = support["range"]
            allowed = bounds is not None and bounds[0] <= value <= bounds[1]
        if not allowed:
            raise ValueError("Shipment features are outside validated coverage.")

    pipeline = model["model"]
    if settings["objective"] == "delay":
        score = pipeline.decision_function(x).reshape(-1, 1)
        return {"delay_probability": float(model["calibrator"].predict_proba(score)[0, 1])}
    days = max(0.0, float(pipeline.predict(x)[0]))
    radius = settings["radius_days"]
    return {"duration_days": days,
            "interval_days": None if radius is None else [max(0.0, days - radius), days + radius]}
