"""Export independent public references and generated U.S. parcel scenarios."""
import argparse
import csv
import json
from collections import defaultdict
from dataclasses import asdict
from datetime import date
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, mean_absolute_error, mean_squared_error

from src.education.geography import states_for
from src.education.precision_pricing import precise_estimate
from src.education.pricing import carrier_rate_profiles, price_estimate, zip_distance
from src.education.public_data import census_points, shipping_reference
from src.us_simulation.lab import load_public_simulation
from src.us_simulation.simulator import (
    LOCATIONS, PERIODS, SimulationConfig, generate, holiday_pressure, holidays, predictions, scenario_features,
)

PRICE_SNAPSHOT = date(2026, 12, 7)
ZCTA_SOURCE = "https://www.census.gov/programs-surveys/geography/guidance/geo-areas/zctas.html"
HOLIDAY_SOURCE = "https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/"
NOAA_SOURCE = "https://www.ncei.noaa.gov/access/storm-events-database/"


def write_table(directory, name, columns, rows, manifest):
    path = directory / f"{name}.csv"
    with path.open("w", newline="", encoding="utf-8") as sink:
        writer = csv.writer(sink)
        writer.writerow(columns)
        count = 0
        for count, row in enumerate(rows, 1):
            writer.writerow(row)
        manifest[name] = {"rows": count}
    manifest[name]["sha256"] = sha256(path.read_bytes()).hexdigest()


def export_references(directory):
    manifest = {}
    reference = shipping_reference()
    write_table(directory, "usps_tariff_cells",
                ("service", "unit", "weight_not_over", "zone", "cents", "worksheet_date", "observed_from", "source"),
                ((service, unit, weight, zone, amount, reference["rate_revision"], reference["compiled_on"], table["source"])
                 for service, table in reference["retail"].items()
                 for unit, rows in table["amounts_cents"].items() for weight, amounts in rows.items()
                 for zone, amount in enumerate(amounts, 1)), manifest)
    write_table(directory, "usps_size_fees", ("service", "fee_code", "cents", "worksheet_date", "source"),
                ((service, fee, value, reference["rate_revision"], table["source"])
                 for service, table in reference["retail"].items()
                 for fee, value in table["fees_cents"].items()), manifest)
    write_table(directory, "carrier_derived_bounds",
                ("carrier", "service", "band_ending_lb", "zone_band_index", "low_cents", "high_cents",
                 "source_revision", "source"),
                ((data["carrier"], service, weight, index, low, high, data["revision"], data["source"])
                 for carrier, data in carrier_rate_profiles().items() if carrier != "version"
                 for service, weights in data["services"].items() for weight, bounds in weights.items()
                 for index, (low, high) in enumerate(bounds, 1)), manifest)
    write_table(directory, "census_zcta_points", ("zcta", "latitude", "longitude", "vintage", "source"),
                ((zcta, *point, 2020, ZCTA_SOURCE) for zcta, point in census_points().items()), manifest)
    write_table(directory, "noaa_onset_priors", ("state", "month", "hazard", "fraction", "years", "source"),
                ((state, month, hazard, share, "2022–2023", NOAA_SOURCE)
                 for state, months in reference["storm_onset_fraction"].items()
                 for month, categories in months.items() for hazard, share in categories.items()), manifest)
    write_table(directory, "service_windows", ("service", "nominal_min_days", "nominal_max_days", "source"),
                ((service, *item["days"], item["source"]) for service, item in reference["service_windows"].items()),
                manifest)
    write_table(directory, "observed_holidays", ("observed_date", "calendar", "source"),
                ((day.isoformat(), "US Federal", HOLIDAY_SOURCE)
                 for year in PERIODS for day in sorted(holidays(year)) if day.year == year), manifest)
    return manifest


def geography_and_prices(frame, seed, pricing_version=1):
    rng = np.random.default_rng(seed)
    pools = defaultdict(list)
    for postal in census_points():
        states = states_for(postal)
        if len(states) == 1 and states[0] in LOCATIONS:
            pools[states[0]].append(postal)
    for side in ("origin", "destination"):
        states = frame[f"{side}_region"]
        frame[f"{side}_zip"] = [pools[state][rng.integers(len(pools[state]))] for state in states]

    output = []
    precision_extras = []
    estimator = precise_estimate if pricing_version == 2 else price_estimate
    for row in frame.itertuples(index=False):
        shipment = {"origin_zip": row.origin_zip, "destination_zip": row.destination_zip,
                    "weight": row.weight_oz / 16, "length": row.length_in, "width": row.width_in,
                    "height": row.height_in, "shipping_date": PRICE_SNAPSHOT}
        estimate = estimator(shipment, row.carrier, row.service) or {}
        output.append((zip_distance(shipment), estimate.get("low_cents"), estimate.get("high_cents"),
                       estimate.get("pricing_basis"), estimate.get("revision")))
        if pricing_version == 2:
            precision_extras.append((
                estimate.get("central_cents"), estimate.get("zone"),
                "/".join(map(str, estimate.get("zone_candidates", ()))),
                estimate.get("zone_evidence"), estimate.get("bracket"), estimate.get("unit"),
                estimate.get("zone_source"), estimate.get("zone_checked_on"),
                estimate.get("included"), estimate.get("excluded"),
            ))
    extra = pd.DataFrame(output, columns=("zcta_distance_mi", "price_low_cents", "price_high_cents",
                                          "pricing_basis", "price_source_revision"))
    for name in ("price_low_cents", "price_high_cents"):
        extra[name] = extra[name].astype("Int64")
    if pricing_version == 2:
        fields = ("price_central_cents", "estimated_carrier_zone", "plausible_zones", "zone_evidence",
                  "billable_weight", "billable_weight_unit", "zone_source", "zone_checked_on",
                  "fees_included", "fees_excluded")
        precision = pd.DataFrame(precision_extras, columns=fields)
        for name in ("price_central_cents", "estimated_carrier_zone"):
            precision[name] = precision[name].astype("Int64")
        extra = extra.join(precision)
    return frame.join(extra)


def export_scenarios(directory, config, exposure_seed, pricing_version=1):
    frame, exposure = generate(config)
    frame = frame.sort_values(["accepted_at", "shipment_id"]).reset_index(drop=True)
    frame["weather_scenario"] = frame.shipment_id.map(exposure)
    frame["simulation_year"] = frame.accepted_at.dt.year
    frame["split"] = frame.simulation_year.map({2022: "train", 2023: "train", 2024: "calibration", 2025: "holdout"})
    frame["holiday_pressure"] = [holiday_pressure(day) for day in frame.accepted_at.dt.date]
    frame["duration_days"] = (frame.delivered_at - frame.accepted_at).dt.total_seconds() / 86400
    frame["deadline_missed"] = (frame.delivered_at > frame.promised_at).astype("Int8").where(frame.delivered_at.notna())
    frame["price_snapshot_date"] = PRICE_SNAPSHOT.isoformat()
    frame = geography_and_prices(frame, exposure_seed, pricing_version)
    assert len(frame) == config.rows_per_period * len(PERIODS) and frame.shipment_id.is_unique
    assert frame.accepted_at.is_monotonic_increasing and frame["weather_scenario"].notna().all()
    assert frame.duration_days.isna().equals(frame.deadline_missed.isna())
    assert frame.price_low_cents.isna().equals(frame.price_high_cents.isna())
    assert frame.price_low_cents.dropna().le(frame.price_high_cents.dropna()).all()
    if pricing_version == 2:
        priced = frame.loc[frame.price_central_cents.notna()]
        assert priced.price_low_cents.le(priced.price_central_cents).all()
        assert priced.price_central_cents.le(priced.price_high_cents).all()
    assert frame.loc[frame.delivered_at.isna(), "status"].isin(("censored", "undelivered")).all()
    assert (frame.promise_recorded_at < frame.accepted_at).all()
    path = directory / "generated_shipments.csv.gz"
    frame.to_csv(path, index=False, float_format="%.5f", compression={"method": "gzip", "mtime": 0})
    frame.head(30).to_csv(directory / "synthetic_sample.csv", index=False, float_format="%.5f")
    meta = {"rows": len(frame), "sha256": sha256(path.read_bytes()).hexdigest(),
            "split": frame.split.value_counts().to_dict(),
            "outcomes": frame.status.value_counts().to_dict(),
            "prices_by_carrier": frame.groupby("carrier").price_low_cents.count().to_dict(),
            "unsupported_price_rows": int(frame.price_low_cents.isna().sum())}
    if pricing_version == 2:
        meta["zone_evidence_counts"] = frame.zone_evidence.value_counts().to_dict()
        meta["price_profile_sha256"] = sha256(
            (Path(__file__).resolve().parents[1] / "references/carrier_precision_v2.json").read_bytes()
        ).hexdigest()
    return frame, exposure, meta


def evaluate_bundle(frame, exposure, models, baseline_late):
    frame = frame.loc[frame.delivered_at.notna()].copy()
    y_days = (frame.delivered_at - frame.accepted_at).dt.total_seconds() / 86400
    y_delay = (frame.delivered_at > frame.promised_at).astype(int)
    predicted_days = predictions(models["duration"], scenario_features(frame, "duration", exposure), "duration")
    predicted_delay = predictions(models["delay"], scenario_features(frame, "delay", exposure), "delay")
    planned_days = (frame.promised_at - frame.accepted_at).dt.total_seconds() / 86400
    return {
        "delivered_rows": len(frame), "late_rate": float(y_delay.mean()),
        "mae_days": mean_absolute_error(y_days, predicted_days),
        "baseline_mae_days": mean_absolute_error(y_days, planned_days),
        "rmse_days": float(np.sqrt(mean_squared_error(y_days, predicted_days))),
        "interval_coverage": float(np.mean(np.abs(predicted_days - y_days) <= models["duration"][2])),
        "brier": brier_score_loss(y_delay, predicted_delay),
        "baseline_brier": brier_score_loss(y_delay, np.full(len(y_delay), baseline_late)),
        "average_precision": average_precision_score(y_delay, predicted_delay),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rows-per-year", type=int, default=30000)
    parser.add_argument("--seed", type=int, default=182071)
    parser.add_argument("--pricing-version", choices=(1, 2), type=int, default=1)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    config = SimulationConfig(seed=args.seed, rows_per_period=args.rows_per_year, public_profile=True)
    refs = export_references(args.output)
    frame, exposure, metadata = export_scenarios(args.output, config, args.seed + 1, args.pricing_version)
    models, pinned = load_public_simulation()
    train = frame[(frame.split == "train") & frame.delivered_at.notna()]
    expected_late = float(train.deadline_missed.mean())
    stress_config = SimulationConfig(seed=args.seed + 2, rows_per_period=args.rows_per_year, public_profile=True,
                                     weather_scale=1.7, disruption_probability=0.22, fixed_slowdown_days=0.5)
    stress, stress_weather = generate(stress_config, years=(2025,))
    summary = {
        "reference_exports": refs, "generated": metadata, "scenario_config": asdict(config),
        "stress_config": asdict(stress_config), "zip_seed": args.seed + 1,
        "price_snapshot_date": PRICE_SNAPSHOT.isoformat(), "prior_training_config": pinned["config"],
        "baseline_late_rate": expected_late,
        "independent_synthetic_holdout": evaluate_bundle(frame[frame.split == "holdout"], exposure,
                                                         models, expected_late),
        "independent_synthetic_stress": evaluate_bundle(stress, stress_weather, models, expected_late),
    }
    if args.pricing_version == 2:
        summary["pricing_version"] = 2
    (args.output / "manifest.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
