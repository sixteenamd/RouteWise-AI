"""Exercise the offline parcel workflow using temporary synthetic test data only."""

import json
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from math import isfinite
from uuid import UUID

import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.utils.validation import check_is_fitted

from src.us_prediction.__main__ import main
from src.us_prediction.artifact import load_reviewed, predict_reviewed


def write_shipments(path):
    start = datetime(2025, 1, 1, 14, tzinfo=timezone.utc)
    lanes = (("USPS", "GROUND_ADVANTAGE", "CA"), ("UPS", "GROUND", "CO"))
    rows = []
    weather_days = []
    for period in range(3):
        for day in range(8):
            afternoon = start + timedelta(days=period * 14 + day)
            weather_days.append((afternoon, day))
            for lane, (carrier, service, destination) in enumerate(lanes):
                for parcel in range(8):
                    accepted = afternoon + timedelta(minutes=2 * parcel + lane)
                    deadline_hours = 72 if lane == 0 else 48
                    late = (parcel + day + lane) % 8 >= 5
                    delivered = accepted + timedelta(
                        hours=deadline_hours + (6 + parcel if late else -18 + parcel),
                    )
                    rows.append({
                        "parcel_key": str(UUID(int=len(rows) + 1, version=4)),
                        "origin_country": "US",
                        "destination_country": "US",
                        "origin_region": "IL",
                        "destination_region": destination,
                        "carrier": carrier,
                        "service": service,
                        "status": "delivered",
                        "first_scan": accepted.isoformat(),
                        "delivered_at": delivered.isoformat(),
                        "observed_at": (delivered + timedelta(minutes=30)).isoformat(),
                        "promised_at": (accepted + timedelta(hours=deadline_hours)).isoformat(),
                        "promise_recorded_at": (accepted - timedelta(hours=1)).isoformat(),
                        "weight_oz": 16 + parcel * 4,
                        "length_in": 10 + (parcel % 4),
                        "width_in": 7 + (parcel % 3),
                        "height_in": "" if parcel in (0, 1) else 4 + (parcel % 3),
                    })
    censored = dict(rows[-1], parcel_key=str(UUID(int=len(rows) + 1, version=4)),
                    status="censored", delivered_at="", observed_at="2025-02-14T00:00Z")
    observed_late = dict(rows[-1], parcel_key=str(UUID(int=len(rows) + 2, version=4)),
                         observed_at="2025-02-16T00:00Z")
    pd.DataFrame([*rows, censored, observed_late]).to_csv(path, index=False)
    shipment = dict(rows[256])
    shipment["accepted_at"] = shipment.pop("first_scan")
    for field in ("parcel_key", "status", "delivered_at", "observed_at"):
        del shipment[field]
    return shipment, weather_days


def write_weather(path, days):
    rows = []
    for afternoon, day in days:
        for region in ("IL", "CA"):
            for source, issued, available, valid, adjustment in (
                ("NOAA_GHCN", -4, -3, -14, 0),
                ("NOAA_HRRR", -3, -2, 6, 3),
                ("NOAA_HRRR", 0, 1, 6, 90),
            ):
                rows.append({
                    "source": source,
                    "region": region,
                    "issued_at": (afternoon + timedelta(hours=issued)).isoformat(),
                    "available_at": (afternoon + timedelta(hours=available)).isoformat(),
                    "valid_at": (afternoon + timedelta(hours=valid)).isoformat(),
                    "temperature_c": 5 + day + adjustment,
                    "precipitation_mm": day % 3,
                    "wind_mps": 3 + day % 4,
                })
    pd.DataFrame(rows).to_csv(path, index=False)


@pytest.mark.parametrize("with_weather", [False, True], ids=["without-weather", "with-weather"])
def test_train_review_and_predict_synthetic_parcels(tmp_path, monkeypatch, with_weather):
    source = tmp_path / "synthetic_shipments.csv"
    shipment, weather_days = write_shipments(source)
    mapping = tmp_path / "synthetic_mapping.json"
    mapping.write_text(json.dumps({"shipment_id": "parcel_key", "accepted_at": "first_scan"}))
    output = tmp_path / "synthetic_artifacts"
    weather = None
    args = [
        "prediction", "train", str(source), "--mapping", str(mapping), "--output", str(output),
        "--confirm-permissioned-data", "--calibration-start", "2025-01-15T00:00Z",
        "--holdout-start", "2025-01-29T00:00Z", "--holdout-end", "2025-02-12T00:00Z",
        "--observed-through", "2025-02-15T00:00Z",
    ]
    if with_weather:
        weather = tmp_path / "synthetic_noaa.csv"
        write_weather(weather, weather_days)
        args.extend(["--weather", str(weather)])
    monkeypatch.setattr("sys.argv", args)
    main()

    report = json.loads((output / "evaluation.json").read_bytes())
    assert report["audit"]["accepted_rows"] == 386
    assert report["windows"]["holdout"]["status_known_by_cutoff"] == {"delivered": 128, "censored": 1}
    assert report["windows"]["holdout"]["outcome_or_status_only_known_later"] == 1

    for objective, estimator in (("duration", Ridge), ("delay", LogisticRegression)):
        evaluation = report["objectives"][objective]
        assert evaluation["rows"] == {"fit": 128, "calibration": 128, "holdout": 128}
        assert evaluation["subgroups"]
        if objective == "duration":
            assert all(isfinite(evaluation["holdout"][metric]) for metric in ("mae_days", "rmse_days"))
            assert 0 <= evaluation["interval_holdout_coverage"] <= 1
        else:
            assert evaluation["holdout"]["positive_count"] == 48
            assert evaluation["holdout"]["calibration"]
            assert evaluation["precision_recall"]
            assert 0 <= evaluation["holdout"]["brier"] <= 1
            assert 0 <= evaluation["holdout"]["average_precision"] <= 1

        candidate = output / f"{objective}.json"
        model_path = output / f"{objective}.skops"
        candidate_bytes = candidate.read_bytes()
        candidate_digest = sha256(candidate_bytes).hexdigest()
        with pytest.raises(ValueError, match="reviewed artifact is required"):
            load_reviewed(model_path, candidate, trusted_manifest_sha256=candidate_digest)

        settings = json.loads(candidate_bytes)
        assert settings["reviewed_for_inference"] is False
        assert settings["sha256"] == sha256(model_path.read_bytes()).hexdigest()
        assert settings["shipments_sha256"] == sha256(source.read_bytes()).hexdigest()
        settings["reviewed_for_inference"] = True
        reviewed = output / f"{objective}-test-review.json"
        reviewed.write_text(json.dumps(settings))
        reviewed_digest = sha256(reviewed.read_bytes()).hexdigest()
        with pytest.raises(ValueError, match="reviewed digest"):
            load_reviewed(model_path, reviewed, trusted_manifest_sha256=candidate_digest)
        model, settings = load_reviewed(model_path, reviewed, trusted_manifest_sha256=reviewed_digest)
        assert isinstance(model["model"].steps[-1][1], estimator)
        check_is_fitted(model["model"])
        if objective == "delay":
            assert isinstance(model["calibrator"], LogisticRegression)
            check_is_fitted(model["calibrator"])

        if weather:
            assert settings["weather_sha256"] == sha256(weather.read_bytes()).hexdigest()
            assert evaluation["weather_missing"]["destination_forecast_temperature_c"] == [64] * 3
            assert settings["coverage"]["features"]["origin_forecast_temperature_c"]["range"] == [8, 15]
            with pytest.raises(ValueError, match="reviewed NOAA archive is required"):
                predict_reviewed(model, settings, shipment)
            changed = tmp_path / "changed_weather.csv"
            changed.write_bytes(weather.read_bytes() + b"\n")
            with pytest.raises(ValueError, match="Weather archive does not match"):
                predict_reviewed(model, settings, shipment, weather_path=changed)
        else:
            assert settings["weather_sha256"] is None
            assert evaluation["weather_missing"] == {}

        prediction = predict_reviewed(model, settings, shipment, weather_path=weather)
        if objective == "duration":
            days = prediction["duration_days"]
            lower, upper = prediction["interval_days"]
            assert all(isfinite(value) for value in (lower, days, upper))
            assert 0 <= lower <= days <= upper
        else:
            assert 0 <= prediction["delay_probability"] <= 1

        with pytest.raises(ValueError, match="outside validated coverage"):
            predict_reviewed(model, settings, dict(shipment, destination_region="NY"), weather_path=weather)
        future = dict(shipment, accepted_at="2025-05-07T14:00Z",
                      promised_at="2025-05-10T14:00Z", promise_recorded_at="2025-05-07T13:00Z")
        with pytest.raises(ValueError, match="outside validated coverage"):
            predict_reviewed(model, settings, future, weather_path=weather)
        with pytest.raises(ValueError, match="features are outside validated coverage"):
            predict_reviewed(model, settings, dict(shipment, weight_oz=200), weather_path=weather)
