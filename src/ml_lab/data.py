"""Read-only evidence and independent, seeded classroom data."""
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from src.us_prediction.ingest import parse_timestamp
from src.us_prediction.train import targets
from src.us_simulation.simulator import SimulationConfig, generate, scenario_features

SEED = 750
DIGESTS = {
    "sample.csv": "4881b538854e604471eb42f1607c8f04c5fa6480d89c4fd8462564f6dff8a63e",
    "expanded.json": "9fdc77abe4132ab7824d1f017c37f221a164c48be599e89fb8b077d250dd0ec3",
    "refit.json": "0cead468e7a876b9b7304648e6ee1f3736adb1d324bef24d051ce585cb076cd1",
}
FIELDS = {
    "simulation_year": ("Metadata", "Acceptance year"),
    "split": ("Metadata", "Suggested export cohort"),
    "origin_region": ("Input", "Origin state code"),
    "destination_region": ("Input", "Destination state code"),
    "carrier": ("Input", "Simulated provider"),
    "service": ("Input", "Service category within carrier"),
    "weight_oz": ("Input", "Parcel mass in ounces"),
    "length_in": ("Input", "Length in inches"),
    "width_in": ("Input", "Width in inches"),
    "height_in": ("Input", "Height in inches"),
    "accepted_at": ("Derived inputs", "Simulated handoff in UTC, supplies calendar features"),
    "promised_at": ("Derived inputs", "Original simulated service deadline in UTC"),
    "weather_scenario": ("Input", "Generated exposure class"),
    "holiday_pressure": ("Input", "Seasonal congestion indicator"),
    "status": ("Excluded outcome", "Delivery observation status"),
    "delivered_at": ("Excluded outcome", "Generated delivery in UTC if observed"),
    "duration_days": ("Target", "Elapsed calendar days"),
    "deadline_missed": ("Target", "1 if later than service deadline, 0 otherwise"),
    "price_central_cents": ("Pricing reference", "Central estimate in US cents, excluded"),
    "price_snapshot_date": ("Pricing reference", "Later price snapshot date, excluded"),
}


@st.cache_data(show_spinner=False, max_entries=3)
def evidence(name):
    path = Path(__file__).resolve().parents[2] / "references" / f"lab_{name}"
    data = path.read_bytes()
    if sha256(data).hexdigest() != DIGESTS[name]:
        raise ValueError("Lab reference failed verification.")
    if name.endswith(".json"):
        return json.loads(data)
    return pd.read_csv(BytesIO(data), parse_dates=["accepted_at", "promised_at", "delivered_at"])


@st.cache_data(show_spinner=False)
def practice_data():
    records, weather = generate(SimulationConfig(seed=SEED, rows_per_period=240, public_profile=True))
    data = scenario_features(records, "duration")
    data["weather"] = records.shipment_id.map(weather)
    data["year"] = records.accepted_at.dt.year
    data["duration"] = targets(records, "duration")
    data["late"] = targets(records, "delay").where(records.delivered_at.notna())
    # Deliberate measurement gaps for the cleaning exercise.
    data.loc[::19, "weight_oz"] = np.nan
    return data


def clean_cases(normalize, convert, allow_missing):
    raw = pd.DataFrame([
        ("A", "UPS", "10", "02"), ("B", " ups ", "12 oz", "04"),
        ("C", "USPS", "9", "05"), ("C", "USPS", "8", "05"),
        ("D", "FEDEX", None, "03"), ("E", "UPS", "7", "01"),
        ("F", "USPS", "15", None), ("G", "FEDEX", "310", "09"),
        ("H", "OTHER", "-1", "05"), ("I", "UPS", "8", "12"),
    ], columns=["id", "carrier", "oz", "day"])
    raw["delivered"] = raw.pop("day").map(lambda d: f"2025-01-{d}T18:00Z" if d else None)
    raw["accepted"] = "2025-01-02T12:00Z"
    out = raw.copy()
    if normalize:
        out["carrier"] = raw.carrier.str.strip().str.upper()
    weight = raw.oz.str.removesuffix(" oz") if convert else raw.oz
    out["oz"] = pd.to_numeric(weight, errors="coerce")
    delivered = parse_timestamp(out.delivered)
    flags = pd.DataFrame({
        "duplicate": raw.id.duplicated(keep=False),
        "category": ~out.carrier.isin(["USPS", "UPS", "FEDEX"]),
        "measurement": ~out.oz.between(4, 320) & ~(raw.oz.isna() & allow_missing),
        "unresolved": delivered.isna(),
        "impossible": delivered < parse_timestamp(raw.accepted),
        "after cutoff": delivered > pd.Timestamp("2025-01-10T23:59Z"),
    })
    fixed = raw.carrier.ne(out.carrier) | (raw.oz.str.endswith(" oz", na=False) & convert)
    keep = ~flags.any(axis=1)
    raw["Review"] = flags.apply(lambda row: ", ".join(row.index[row]) or "Ready", axis=1)
    return raw, out[keep], int((fixed & keep).sum())
