import json
from datetime import date, datetime, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from src.education.advisories import fetch_forecast, shipping_forecast, weather_signals
from src.education.assistant import answer, offline_intent
from src.education.prediction import evaluate_shipment, recommendation
from src.education.pricing import price_label, retail_estimate
from src.education.public_data import census_points, shipping_reference
from src.us_simulation.lab import load_public_simulation
from src.validation import validate_shipment

APP = Path(__file__).resolve().parents[1] / "app.py"
SHIPMENT = {
    "mode": "Personal", "origin_zip": "90210", "destination_zip": "80202",
    "shipping_date": date(2026, 12, 7), "priority": "Cheapest",
    "weight": 8, "length": 14, "width": 10, "height": 8,
}


@pytest.mark.parametrize(("service", "weight", "zone", "expected_cents"), [
    ("GROUND_ADVANTAGE", 0.25, 1, 840), ("GROUND_ADVANTAGE", 0.5, 8, 1020),
    ("GROUND_ADVANTAGE", 0.75, 4, 1110), ("GROUND_ADVANTAGE", 0.95, 6, 1210),
    ("GROUND_ADVANTAGE", 8, 1, 1540), ("GROUND_ADVANTAGE", 8, 8, 3455),
    ("GROUND_ADVANTAGE", 9, 5, 2280), ("GROUND_ADVANTAGE", 13, 2, 1975),
    ("PRIORITY_MAIL", 0.7, 2, 1200), ("PRIORITY_MAIL", 2, 3, 1395),
    ("PRIORITY_MAIL", 8, 1, 1705), ("PRIORITY_MAIL", 8, 8, 5380),
])
def test_usps_prices_match_reference_workbook_cells(service, weight, zone, expected_cents):
    item = retail_estimate(SHIPMENT | {"weight": weight}, "USPS", service, confirmed_zone=zone)
    assert item["low_cents"] == item["high_cents"] == expected_cents


def test_prices_include_size_fees_and_decline_unsupported_cases():
    oversized = SHIPMENT | {"weight": 2, "length": 24, "width": 16, "height": 10}
    estimate = retail_estimate(oversized, "USPS", "GROUND_ADVANTAGE", confirmed_zone=1)
    assert estimate["bracket"] == "28"
    assert estimate["fee_cents"] == 2550
    assert price_label(retail_estimate(SHIPMENT, "USPS", "PRIORITY_MAIL")) == "$17.05–$53.80"
    for change in ({"origin_zip": "00000"}, {"destination_zip": "96813"},
                   {"weight": 71}, {"length": 90}, {"shipping_date": date(2027, 1, 17)}):
        assert retail_estimate(SHIPMENT | change, "USPS", "GROUND_ADVANTAGE") is None
    assert retail_estimate(SHIPMENT, "FEDEX", "GROUND") is None
    assert retail_estimate(SHIPMENT, "UPS", "GROUND") is None


def forecast_fixture():
    return {"properties": {"periods": [
        {"name": "Monday", "startTime": "2026-12-07T09:00:00-07:00", "endTime": "2026-12-07T18:00:00-07:00",
         "shortForecast": "Snow and strong winds", "probabilityOfPrecipitation": {"value": 80},
         "windSpeed": "30 mph", "temperature": 18, "temperatureUnit": "F"},
    ]}}


def test_nws_forecast_is_official_and_limited_to_shipment_date():
    point = tuple(census_points()["80202"])
    url = "https://api.weather.gov/gridpoints/BOU/50,60/forecast"
    opener = Mock(side_effect=[BytesIO(json.dumps({"properties": {"forecast": url}}).encode()),
                               BytesIO(json.dumps(forecast_fixture()).encode())])
    snapshot = fetch_forecast(point, opener=opener, now=datetime(2026, 12, 7, tzinfo=timezone.utc))
    assert snapshot["source"] == url
    assert shipping_forecast(snapshot, SHIPMENT["shipping_date"])[0]["precip"] == 80
    assert weather_signals(snapshot["periods"][0]) == [
        "Snow mentioned", "Forecast wind reaches 30 mph", "Period temperature at or below freezing",
    ]
    assert shipping_forecast(snapshot, date(2026, 12, 18)) == []
    assert all(call.kwargs["timeout"] == 4 for call in opener.call_args_list)
    bad = Mock(return_value=BytesIO(b'{"properties":{"forecast":"https://example.org/gridpoints/X/1,2/forecast"}}'))
    with pytest.raises(ValueError, match="Unrecognized NWS"):
        fetch_forecast(point, opener=bad)
    bad.assert_called_once()


def test_public_bundle_renders_ranked_coverage_and_explains_its_sources(monkeypatch):
    monkeypatch.setattr("src.education.prediction.validate_shipment",
                        lambda shipment: validate_shipment(shipment, today=SHIPMENT["shipping_date"]))
    models, report = load_public_simulation()
    assert report["intake"]["accepted_rows"] == 16000
    assert report["objectives"]["delay"]["legacy_on_same_cohorts"]["holdout"]["brier"] > 0
    assert shipping_reference()["noaa_record_counts"] == {"2022": 69887, "2023": 75593}
    options = evaluate_shipment(models, SHIPMENT, "CA", "CO")
    winner, explanation = recommendation(options, (), SHIPMENT, None)
    assert winner["service"] == "GROUND_ADVANTAGE" and "Lowest upper end" in explanation
    assert sum(bool(option["retail"]) for option in options) == 2
    assert all(len(option["scenarios"]) == 5 for option in options)
    question = "How were these prices estimated?"
    assert offline_intent(question) == "pricing"
    explanation = answer("pricing", question, records=[], shipment=SHIPMENT, result={"options": options},
                         quotes=(), alerts={}, usps_note="", predict=Mock())
    assert "zones 1–8" in explanation and "s-pm-retail.csv" in explanation and "$15.40" in explanation
    for phrase, name in (("rainy weather", "Heavy rain"), ("snowstorm", "Snowstorm"),
                         ("strong winds", "Strong winds"), ("severe regional disruption", "Severe regional disruption")):
        question = f"How would {phrase} change the modeled delivery?"
        forecast = answer(offline_intent(question), question, records=[], shipment=SHIPMENT,
                          result={"options": options, "selected": ("USPS", "GROUND_ADVANTAGE")},
                          quotes=(), alerts={}, usps_note="", predict=Mock())
        assert f"{name} gives" in forecast and "percentage points" in forecast


def test_dashboard_shows_automatic_weather_on_the_first_submission(monkeypatch):
    point = tuple(census_points()["80202"])
    mock = Mock(return_value=({}, {point: {"periods": [{
        "date": date.today().isoformat(), "until": date.today().isoformat() + "T18:00:00-07:00",
        "period": "Today", "summary": "Snow and strong winds", "precip": 80,
        "temperature": 18, "unit": "F", "wind": "30 mph",
    }], "source": "https://api.weather.gov/gridpoints/BOU/50,60/forecast", "retrieved": "2026-12-07T15:00:00Z"}}))
    monkeypatch.setattr("app_pages.education_advisories.current_conditions", mock)
    app = AppTest.from_file(APP).run()
    next(button for button in app.button if button.label == "Analyze My Shipment").click().run()
    assert not app.exception, app.exception
    assert any("Snow and strong winds" in item.value for item in app.markdown)
    assert any("Endpoint forecast unavailable" in item.value for item in app.info)
    assert any("Published retail estimate" == item.label for item in app.metric)
    mock.assert_called_once()
