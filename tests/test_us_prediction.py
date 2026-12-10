import json
from pathlib import Path
from hashlib import sha256
from uuid import UUID
from unittest.mock import Mock

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.us_prediction import artifact, train
from src.us_prediction.__main__ import main
from src.us_prediction.ingest import read_shipments, validate_shipments
from src.us_prediction.weather import load_archive, weather_features


def record(number=1, **updates):
    case = {
        "shipment_id": str(UUID(int=number, version=4)),
        "origin_country": "US", "destination_country": "US",
        "origin_region": "IL", "destination_region": "CA",
        "carrier": "USPS", "service": "GROUND_ADVANTAGE",
        "status": "delivered",
        "accepted_at": "2025-01-02T12:00:00Z",
        "delivered_at": "2025-01-04T08:00:00-08:00",
        "observed_at": "2025-01-04T18:00:00Z",
        "promised_at": "2025-01-04T15:00:00Z",
        "promise_recorded_at": "2025-01-02T11:00:00Z",
        "weight_oz": "16",
    }
    return {**case, **updates}


@pytest.mark.parametrize("suffix", ["csv", "parquet"])
def test_local_formats_and_mapped_optional_fields(tmp_path, suffix):
    data = pd.DataFrame([record(1), record(2, weight_oz="")]).rename(
        columns={"weight_oz": "pkg_oz", "accepted_at": "handoff"}
    )
    path = tmp_path / f"partner.{suffix}"
    if suffix == "csv":
        data.to_csv(path, index=False)
    else:
        data["handoff"] = pd.to_datetime(data["handoff"], utc=True)
        data.to_parquet(path, index=False)
    rows, report = read_shipments(path, {"weight_oz": "pkg_oz", "accepted_at": "handoff"})
    assert len(rows) == report["delivered_with_original_promise"] == 2
    assert report["missing"]["weight_oz"] == 1
    assert rows.delivered_at.iloc[0] == train.as_utc("2025-01-04T16:00:00Z")


def test_privacy_rejects_sensitive_columns_and_malformed_identifiers(tmp_path, monkeypatch, capsys):
    path = tmp_path / "local.csv"
    raw = pd.DataFrame([record(shipment_id="PRIVATE-TRACKING-ID")])
    with pytest.raises(ValueError, match="Remove sensitive columns"):
        validate_shipments(raw.assign(Tracking_Number="PRIVATE"))
    raw.assign(unknown="private string").to_csv(path, index=False)
    monkeypatch.setattr("sys.argv", ["prediction", "audit", str(path)])
    main()
    output = capsys.readouterr().out
    assert "PRIVATE" not in output and "private string" not in output
    assert json.loads(output)["invalid"]["shipment_id"] == 1


def test_quality_deduplication_and_original_promise_cutoff():
    rows, report = validate_shipments(pd.DataFrame([
        record(1), record(1), record(2, destination_country="CA"),
        record(3, observed_at="2025-01-03T18:00:00Z"),
        record(4, promise_recorded_at="2025-01-03T18:00:00Z", weight_oz="-1"),
        record(5, status="censored", delivered_at=None),
        record(6, accepted_at="2025-01-02T12:00:00"),
        record(7, promised_at="2025-01-06T15:00:00Z"),
    ]))
    assert report["accepted_rows"] == 3
    assert report["invalid"]["duplicate_id"] == 2
    assert report["invalid"]["geography"] == 1
    assert report["invalid_optional_measure"]["weight_oz"] == 1
    assert report["status_counts"]["censored"] == 1
    assert report["delivered_with_original_promise"] == 1
    assert pd.isna(rows.promised_at.iloc[0])


def test_chronological_windows_respect_label_availability():
    rows, _ = validate_shipments(pd.DataFrame([
        record(1), record(2, observed_at="2025-01-06T18:00:00Z"),
        record(3, accepted_at="2025-01-05T12:00:00Z",
               delivered_at="2025-01-06T12:00:00Z", observed_at="2025-01-06T18:00:00Z"),
        record(4, accepted_at="2025-01-07T12:00:00Z",
               delivered_at="2025-01-09T12:00:00Z", observed_at="2025-01-09T18:00:00Z"),
        record(5, accepted_at="2025-01-08T12:00:00Z", status="undelivered",
               delivered_at=None, observed_at="2025-01-10T18:00:00Z"),
    ]))
    fit, cal, final = train.chronological_cohorts(
        rows, *map(train.as_utc, [
            "2025-01-05T00:00Z", "2025-01-07T00:00Z", "2025-01-09T00:00Z", "2025-01-11T00:00Z",
        ])
    )
    assert len(fit) == len(cal) == len(final) == 1
    assert train.targets(final, "duration").tolist() == [2.0]
    assert train.targets(fit, "delay").tolist() == [1]
    assert set(train.features(fit, "delay")) == set(train.LANE + train.CALENDAR + [
        "weight_oz", "length_in", "width_in", "height_in", "promise_hours",
    ])
    for objective in ("duration", "delay"):
        candidate, report = train.fit_objective((fit, cal, final), objective)
        assert candidate is None and "Insufficient eligible rows" in report["unavailable"]


def write_weather(path):
    path.write_text(
        "source,region,issued_at,available_at,valid_at,temperature_c,precipitation_mm,wind_mps\n"
        "NOAA_GHCN,IL,2025-01-02T08:00Z,2025-01-02T09:00Z,2025-01-01T00:00Z,2,,4\n"
        "NOAA_GHCN,IL,2025-01-02T11:00Z,2025-01-02T13:00Z,2025-01-02T00:00Z,9,1,5\n"
        "NOAA_HRRR,CA,2025-01-02T10:00Z,2025-01-02T11:00Z,2025-01-02T18:00Z,6,2,5\n"
        "NOAA_HRRR,CA,2025-01-02T11:00Z,2025-01-02T13:00Z,2025-01-02T18:00Z,8,1,7\n"
    )


def test_weather_join_uses_release_time_and_separate_endpoints(tmp_path):
    path = tmp_path / "weather.csv"
    write_weather(path)
    archive, digest = load_archive(path)
    rows, _ = validate_shipments(pd.DataFrame([record()]))
    result = weather_features(rows, archive).iloc[0]
    assert result.origin_observation_temperature_c == 2
    assert result.destination_forecast_temperature_c == 6
    assert pd.isna(result.origin_forecast_temperature_c)
    assert pd.isna(result.origin_observation_precipitation_mm)
    archive.loc[:, "temperature_c"] = 99
    assert load_archive(path)[0].temperature_c.tolist() != archive.temperature_c.tolist()
    path.write_text(path.read_text().replace(",6,2,5", ",7,2,5"))
    assert load_archive(path)[1] != digest


@pytest.mark.parametrize("old,new", [
    ("NOAA_GHCN", "unknown"),
    ("2025-01-01T00:00Z", "2025-01-03T00:00Z"),
    ("2025-01-02T09:00Z", "2025-01-02T07:00Z"),
])
def test_rejects_invalid_archive(tmp_path, old, new):
    path = tmp_path / "weather.csv"
    write_weather(path)
    path.write_text(path.read_text().replace(old, new))
    with pytest.raises(ValueError):
        load_archive(path)


def test_no_data_training_run_only_writes_diagnostics(tmp_path, monkeypatch):
    path = tmp_path / "local.parquet"
    pd.DataFrame([record()]).iloc[:0].to_parquet(path, index=False)
    output = tmp_path / "out"
    argv = [
        "prediction", "train", str(path), "--calibration-start", "2025-02-01T00:00Z",
        "--holdout-start", "2025-03-01T00:00Z", "--holdout-end", "2025-04-01T00:00Z",
        "--observed-through", "2025-05-01T00:00Z", "--output", str(output),
    ]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as stopped:
        main()
    assert stopped.value.code == 2 and not output.exists()
    monkeypatch.setattr("sys.argv", argv + ["--confirm-permissioned-data"])
    main()
    assert [p.name for p in output.iterdir()] == ["evaluation.json"]
    report = json.loads((output / "evaluation.json").read_text())
    assert all("unavailable" in result for result in report["objectives"].values())


def test_interval_and_metric_logic_without_model_training(monkeypatch):
    monkeypatch.setattr(train, "MIN_ROWS", 9)
    actual = pd.Series([0, 1] * 5)
    assert train.interval_radius(actual, [0] * 10) == 1.0
    assert train.interval_radius(actual[:5], [0] * 5) is None
    metrics = train.evaluate(actual, actual.to_numpy(), [0.5] * 10, "delay")
    assert metrics["brier"] == 0
    assert metrics["average_precision"] == 1
    assert metrics["baseline_brier"] == 0.25


def test_artifact_requires_review_digest_and_coverage(tmp_path):
    candidate = (train.build_pipeline(train.LANE + train.CALENDAR, train.Ridge()), None, None,
                 {"lanes": [], "features": {}})
    artifact.save_candidate(tmp_path, "duration", candidate, {"weather_sha256": None})
    path = tmp_path / "duration.skops"
    manifest = tmp_path / "duration.json"
    with pytest.raises(ValueError, match="digest"):
        artifact.load_reviewed(path, manifest, trusted_manifest_sha256="incorrect")
    digest = sha256(manifest.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="reviewed artifact"):
        artifact.load_reviewed(path, manifest, trusted_manifest_sha256=digest)
    settings = json.loads(manifest.read_text())
    settings.update(reviewed_for_inference=True, holdout_start="2025-01-01T00:00Z",
                    holdout_end="2025-02-01T00:00Z")
    manifest.write_text(json.dumps(settings))
    reviewed, settings = artifact.load_reviewed(
        path, manifest, trusted_manifest_sha256=sha256(manifest.read_bytes()).hexdigest()
    )
    assert isinstance(reviewed["model"], artifact.Pipeline)
    inputs = record()
    for key in ("delivered_at", "observed_at", "status", "shipment_id"):
        inputs.pop(key)
    model = Mock()
    with pytest.raises(ValueError, match="outside validated coverage"):
        artifact.predict_reviewed({"model": model}, settings, inputs)
    model.predict.assert_not_called()


@pytest.mark.parametrize("previous_area", [None, "U.S. Delivery Prediction", "Prediction Workflow"])
def test_model_lab_defaults_to_prediction_workflow(previous_area):
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py").run()
    app.switch_page("app_pages/ml_predictions.py").run()
    if previous_area:
        app.session_state["research_area"] = previous_area
    app.radio(key="delivery_section").set_value("Model Lab & Methodology").run()
    assert not app.exception
    assert app.radio(key="research_area").value == "Modeling & Prediction Workflow"
    assert app.radio(key="research_area").options == [
        "Modeling & Prediction Workflow", "U.S. Last-Mile Routing",
        "U.S. Delivery Simulation Lab", "Historical Industry Research",
    ]
    assert any(item.value == "Modeling & Prediction Workflow" for item in app.subheader)


@pytest.mark.parametrize("objective", ["duration", "delay"])
def test_fit_calibration_and_holdout_are_disjoint_in_candidate_workflow(monkeypatch, objective):
    # Exercise orchestration with test doubles. No estimator is fitted on these unit cases.
    monkeypatch.setattr(train, "MIN_ROWS", 2)
    monkeypatch.setattr(train, "MIN_CLASS", 1)
    monkeypatch.setattr(train, "MIN_SUBGROUP", 2)
    rows, _ = validate_shipments(pd.DataFrame([
        record(index, promised_at="2025-01-04T17:00Z" if index % 2 == 0 else "2025-01-04T15:00Z")
        for index in range(1, 7)
    ]))
    fit, cal, final = rows.iloc[:2], rows.iloc[2:4], rows.iloc[4:]
    pipeline = Mock()
    pipeline.fit.return_value = pipeline
    pipeline.predict.return_value = pd.Series([1.0, 3.0]).to_numpy()
    pipeline.decision_function.return_value = pd.Series([-1.0, 1.0]).to_numpy()
    pipeline.predict_proba.return_value = pd.DataFrame([[0.8, 0.2], [0.3, 0.7]]).to_numpy()
    calibrator = Mock()
    calibrator.fit.return_value = calibrator
    calibrator.predict_proba.return_value = pipeline.predict_proba.return_value
    monkeypatch.setattr(train, "build_pipeline", Mock(return_value=pipeline))
    monkeypatch.setattr(train, "LogisticRegression", Mock(return_value=calibrator))
    # A two-row unit calibration set cannot provide a 90% finite-sample interval.
    monkeypatch.setattr(train, "ALPHA", 0.4)

    candidate, report = train.fit_objective((fit, cal, final), objective)

    assert pipeline.fit.call_args.args[0].index.tolist() == [0, 1]
    assert candidate[-1]["lanes"] == [["USPS", "GROUND_ADVANTAGE", "IL", "CA"]]
    if objective == "delay":
        assert calibrator.fit.call_args.args[1].index.tolist() == [2, 3]
        assert [call.args[0].index.tolist() for call in pipeline.decision_function.call_args_list] == [
            [2, 3], [4, 5],
        ]
        assert "precision_recall" in report
    else:
        assert [call.args[0].index.tolist() for call in pipeline.predict.call_args_list] == [
            [4, 5], [2, 3],
        ]
        assert "interval_holdout_coverage" in report
    json.dumps(report, allow_nan=False)
    json.dumps(candidate[-1], allow_nan=False)
