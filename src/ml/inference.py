"""Run local Olist inference on the purchase-time feature contract."""

from src.ml.olist import FEATURES


def predict(models, features):
    """Return delay probabilities and duration days for prepared Olist rows."""
    inputs = features.loc[:, FEATURES]
    return {
        "late_probability": models["late"].predict_proba(inputs)[:, 1],
        "duration_days": models["duration_days"].predict(inputs).clip(min=0),
    }
