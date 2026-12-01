"""Release and load the reviewed Olist duration pipeline."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import skops.io

MODEL_DIR = Path(__file__).resolve().parents[2] / "models" / "olist_duration"
SOURCE_SHA256 = "967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784"
TRUSTED_TYPES = [
    "numpy.dtype",
    "sklearn._loss.link.IdentityLink",
    "sklearn._loss.link.Interval",
    "sklearn._loss.loss.AbsoluteError",
    "sklearn.ensemble._hist_gradient_boosting.binning._BinMapper",
    "sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor",
]


def load_duration_model(directory=MODEL_DIR):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    artifact = (directory / "duration.skops").read_bytes()
    if sha256(artifact).hexdigest() != manifest["artifact_sha256"]:
        raise ValueError("The duration model does not match its reviewed manifest.")
    return skops.io.loads(artifact, trusted=TRUSTED_TYPES), manifest


def main():
    from src.ml.olist import load_orders
    from src.ml.train import train_models

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--olist-zip", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if sha256(args.olist_zip.read_bytes()).hexdigest() != SOURCE_SHA256:
        parser.error("The Olist ZIP differs from the reviewed data snapshot.")
    models, results = train_models(load_orders(args.olist_zip))
    duration = results["duration_days"]
    winner = duration["selected"]
    artifact = skops.io.dumps(models["duration_days"])
    # Verify that the release can be loaded with the fixed allowlist before writing it.
    skops.io.loads(artifact, trusted=TRUSTED_TYPES)
    manifest = {
        "model_version": "olist-duration-v1",
        "estimator": winner,
        "source_sha256": SOURCE_SHA256,
        "artifact_sha256": sha256(artifact).hexdigest(),
        "holdout_start": "2018-07-01",
        "holdout_end": "2018-08-31",
        "holdout_orders": duration["counts"]["holdout"],
        "mae_days": duration["holdout"][winner]["mae_days"],
        "baseline_mae_days": duration["holdout"]["median"]["mae_days"],
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "duration.skops").write_bytes(artifact)
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
