from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.us_prediction.artifact import load_reviewed
from src.us_prediction.ingest import validate_shipments
from src.us_simulation import lab
from src.us_simulation.simulator import (
    SimulationConfig, add_service_days, generate, scenario, scenario_features,
)


def test_generator_is_reproducible_and_validates_in_the_existing_intake():
    config = SimulationConfig(rows_per_period=128)
    raw, weather = generate(config)
    repeated, repeated_weather = generate(config)
    pd.testing.assert_frame_equal(raw, repeated)
    pd.testing.assert_series_equal(weather, repeated_weather)
    accepted, audit = validate_shipments(raw)
    assert audit["accepted_rows"] == 512
    assert set(accepted.carrier) == {"USPS", "UPS", "FEDEX"}
    assert set(accepted.status) == {"delivered", "undelivered", "censored"}
    assert accepted.promise_recorded_at.le(accepted.accepted_at).all()
    assert not raw.columns.str.contains("tracking|street|email").any()
    x = scenario_features(accepted, "delay", weather)
    assert not {"shipment_id", "observed_at", "delivered_at", "status"}.intersection(x.columns)
    assert x.filter(regex=r"^weather_").sum(axis=1).eq(1).all()


def test_holiday_and_weekend_calendar():
    day_before_holiday = date(2025, 7, 3)
    assert add_service_days(day_before_holiday, "USPS", 1) == date(2025, 7, 5)
    assert add_service_days(day_before_holiday, "UPS", 1) == date(2025, 7, 7)
    with pytest.raises(ValueError, match="supported simulated service date"):
        scenario("UPS", "GROUND", "CA", "NY", date(2025, 7, 5), 16, (8, 8, 8))


def test_synthetic_bundle_is_pinned_and_separate_from_operational_loader(tmp_path, monkeypatch):
    model, report = lab.load_simulation()
    assert report["kind"] == "synthetic_us_parcel_simulation"
    manifest = lab.BUNDLE / "results.json"
    with pytest.raises(ValueError, match="compatible, reviewed artifact"):
        load_reviewed(lab.BUNDLE / "models.skops", manifest, trusted_manifest_sha256=lab.MANIFEST_DIGEST)
    (tmp_path / "results.json").write_bytes(manifest.read_bytes() + b"\n")
    monkeypatch.setattr(lab, "BUNDLE", tmp_path)
    with pytest.raises(ValueError, match="manifest checksum"):
        lab.load_simulation()

    deadline, results = lab.predict_scenario(
        model, "USPS", "GROUND_ADVANTAGE", "CA", "FL", date(2025, 11, 24), 32, (12, 8, 6),
        ("Clear", "Severe regional disruption"),
    )
    assert deadline.date() > date(2025, 11, 24)
    assert results[1]["days"] > results[0]["days"]
    assert results[1]["delay_risk"] > results[0]["delay_risk"]
    for result in results:
        low, high = result["interval"]
        assert 0 <= low <= result["days"] <= high
        assert 0 <= result["delay_risk"] <= 1


def test_streamlit_lab_labels_historical_date_and_shows_distribution_shift():
    path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(path).run().switch_page("app_pages/ml_predictions.py").run()
    app.radio(key="delivery_section").set_value("Model Lab & Methodology").run()
    app.radio(key="research_area").set_value("U.S. Delivery Simulation Lab").run()
    assert not app.exception and not app.error
    assert app.date_input[0].label == "Historical simulation date (2025, UTC)"
    assert app.date_input[0].value == date(2025, 11, 24)

    comparison = app.table[0].value.set_index("Synthetic metric")
    assert comparison.loc["90% interval coverage"].to_dict() == {
        "Normal holdout": "89.6%", "Stress test": "48.1%",
    }
    assert comparison.loc["Delay Brier score"].to_dict() == {
        "Normal holdout": "0.142", "Stress test": "0.502",
    }
    explanation = next(item.value for item in app.markdown if "Distribution shift occurs" in item.value)
    assert "same trained models" in explanation
    assert "more frequent disruptions" in explanation
    assert "probabilities became less accurate" in explanation
    assert "Both evaluations use synthetic shipments." in explanation
    assert any("Lower Brier scores are better." in item.value for item in app.caption)


def test_streamlit_lab_submits_and_does_not_enable_operational_predictions():
    path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(path).run().switch_page("app_pages/ml_predictions.py").run()
    app.radio(key="delivery_section").set_value("Model Lab & Methodology").run()
    app.radio(key="research_area").set_value("U.S. Delivery Simulation Lab").run()
    assert not app.exception
    assert "Synthetic-data simulation" in app.warning[0].value
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert sum(metric.label == "Simulated deadline miss probability" for metric in app.metric) == 2
    app.date_input[0].set_value(date(2025, 11, 23))
    app.button[0].click().run()
    assert not app.exception
    assert "Choose a supported simulated service date" in app.error[0].value
    assert not app.metric
    app.radio(key="research_area").set_value("Modeling & Prediction Workflow").run()
    assert not app.exception and not app.error
    assert any(item.value == "Modeling & Prediction Workflow" for item in app.subheader)
    assert not app.metric
