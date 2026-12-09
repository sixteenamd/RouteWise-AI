import json
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from src.carrier_quotes import ESTIMATE_TYPES, GUARANTEES, create_quote
from src.education.advisories import active_items, fetch_forecast, fetch_observation, shipping_forecast, weather_signals
from src.education.assistant import answer, offline_intent
from src.education.prediction import cheapest_details, evaluate_shipment, option_key, price_matches, recommendation
from src.education.precision_pricing import precise_estimate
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


def entered_quote(carrier, service, amount, shipment=SHIPMENT, **conditions):
    tender = {"tender": "Drop-off", "destination_type": "Residential"} | conditions
    ship_date = shipment["shipping_date"]
    return create_quote(
        carrier=carrier, service=service, total_text=amount, complete_total=True,
        shipping_date=ship_date, obtained=ship_date, today=ship_date, guarantee=GUARANTEES[0],
        estimate_type=ESTIMATE_TYPES[0], shipment=shipment, package_confirmed=True, pricing_tier="Retail",
        discounts="None", surcharges="None", **tender,
    )


@pytest.fixture
def modeled_options(monkeypatch):
    monkeypatch.setattr("src.education.prediction.validate_shipment",
                        lambda shipment: validate_shipment(shipment, today=SHIPMENT["shipping_date"]))
    models, _ = load_public_simulation()
    return evaluate_shipment(models, SHIPMENT, "CA", "CO")


@pytest.mark.parametrize("carrier", ["UPS", "FedEx"])
def test_single_entered_quote_and_usps_ranges_do_not_produce_overall_winner(modeled_options, carrier):
    quotes = [entered_quote(carrier, "Ground", "12.00")]
    assert price_matches(modeled_options, quotes, SHIPMENT)[(carrier.upper(), "GROUND")][1] == 12
    winner, reason = recommendation(modeled_options, quotes, SHIPMENT, None)
    assert winner is None and "No overall Cheapest recommendation" in reason
    entered, retail, comparison, *estimate_notes = cheapest_details(modeled_options, quotes, SHIPMENT)
    assert f"{carrier} Ground · $12.00" in entered
    assert "USPS Ground Advantage $21.80" in retail and "USPS Priority Mail $28.50" in retail
    assert "lowest central estimate" in comparison
    assert any("Historical UPS retail-based range" in line for line in estimate_notes)
    assert any("FedEx retail" in line for line in estimate_notes)
    assert any("overall cheapest service cannot be determined" in line for line in estimate_notes)
    missing = [option | {"price_estimate": None} for option in modeled_options]
    assert any(("FedEx Ground" if carrier == "UPS" else "UPS Ground") in line
               for line in cheapest_details(missing, quotes, SHIPMENT) if line.startswith("Price unavailable"))
    for preference in ("Fastest", "Balanced"):
        shipment = SHIPMENT | {"priority": preference}
        before, explanation = recommendation(modeled_options, (), shipment, None)
        assert recommendation(modeled_options, quotes, shipment, None) == (before, explanation)


def test_cheapest_compares_entered_prices_only_within_matching_terms(modeled_options):
    quotes = [
        entered_quote("UPS", "Ground", "12.00"),
        entered_quote("FedEx", "Ground", "14.00"),
        entered_quote("USPS", "Ground Advantage", "10.00", tender="Pickup"),
    ]
    assert recommendation(modeled_options, quotes, SHIPMENT, None)[0] is None
    notes = cheapest_details(modeled_options, quotes, SHIPMENT)
    assert any("Lowest eligible entered quote (Drop-off, Residential): UPS Ground · $12.00" in note for note in notes)
    assert any("Only eligible entered quote (Pickup, Residential): USPS Ground Advantage · $10.00" in note for note in notes)
    services = {
        ("USPS", "GROUND_ADVANTAGE"): ("USPS", "Ground Advantage"),
        ("USPS", "PRIORITY_MAIL"): ("USPS", "Priority Mail"),
        ("UPS", "GROUND"): ("UPS", "Ground"),
        ("UPS", "2ND_DAY_AIR"): ("UPS", "2nd Day Air"),
        ("FEDEX", "GROUND"): ("FedEx", "Ground"),
        ("FEDEX", "2DAY"): ("FedEx", "2Day"),
    }
    all_quotes = [entered_quote(*services[option_key(option)], str(12 + number))
                  for number, option in enumerate(modeled_options)]
    winner, reason = recommendation(modeled_options, all_quotes, SHIPMENT, None)
    assert winner is modeled_options[0] and "Lowest comparable user-entered price" in reason


def test_mixed_cheapest_evidence_is_visible_on_the_dashboard_and_in_the_assistant(monkeypatch):
    def dated_retail(shipment, carrier, service):
        return precise_estimate(shipment | {"shipping_date": SHIPMENT["shipping_date"]}, carrier, service)

    monkeypatch.setattr("src.education.prediction.precise_estimate", dated_retail)
    app = AppTest.from_file(APP).run()
    next(button for button in app.button if button.label == "Analyze My Shipment").click().run()
    app.switch_page("app_pages/ml_predictions.py").run()
    shipment = app.session_state["shipment"]
    app.session_state["carrier_quotes"] = [entered_quote("UPS", "Ground", "12.00", shipment)]
    for preference, heading, reason in (
        ("Fastest", "Delivery Time Outlook", "Shortest modeled duration"),
        ("Balanced", "Cost &amp; Delivery Outlook", "price was excluded"),
        ("Cheapest", "Shipping Cost Outlook", "No overall Cheapest recommendation"),
    ):
        app.radio(key="rw_priority_delivery").set_value(preference).run()
        panel = next(item.value for item in app.markdown if 'class="rw-outlook"' in item.value)
        assert heading in panel and reason in panel
        assert any('class="rw-outlook-prices"' in item.value for item in app.markdown) == (preference == "Cheapest")
    assert not app.exception
    assert any(metric.value == "No overall cheapest" for metric in app.metric)
    table = next(item.value for item in app.markdown if 'class="rw-outlook-prices"' in item.value)
    assert table.count('<th scope="row">') == 6
    assert "Eligible user-entered quote</small></th>" in table and "$12.00" in table
    assert "Published USPS retail estimate</small></th>" in table and "$21.80" in table
    assert "Historical UPS retail-based range" in table and "Published FedEx retail estimate" in table
    sources = next(panel for panel in app.expander if panel.label == "Pricing sources & methodology")
    assert not sources.proto.expanded
    assert any("UPS Ground · $12.00" in item.value for item in sources.markdown)
    assert any("Source dated" in item.value for item in sources.markdown)
    app.switch_page("app_pages/ml_predictions.py").run()
    app.radio(key="delivery_section").set_value("Carrier quotes").run()
    assert not app.exception
    assert list(app.dataframe[0].value["Quoted USD"]) == ["$12.00"]
    assert set(app.dataframe[0].value["Rank"]) == {"—"}
    app.switch_page("app_pages/recommendations.py").run()
    app.chat_input[0].set_value("What is the cheapest option?").run()
    assert not app.exception
    response = app.session_state["guidance_messages"][-1][1]
    assert all(text in response for text in (
        "No overall Cheapest recommendation", "UPS Ground · $12.00", "USPS Ground Advantage $21.80",
    ))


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
    assert winner["service"] == "GROUND_ADVANTAGE" and "Lowest estimated postage" in explanation
    assert sum(bool(option["retail"]) for option in options) == 2
    assert all(len(option["scenarios"]) == 5 for option in options)
    question = "How were these prices estimated?"
    assert offline_intent(question) == "pricing"
    explanation = answer("pricing", question, records=[], shipment=SHIPMENT, result={"options": options},
                         quotes=(), alerts={}, usps_note="", predict=Mock())
    assert "Estimated zone · 5" in explanation and "s-pm-retail.csv" in explanation and "$21.80" in explanation
    assert "Historical UPS retail-based range" in explanation and "FedEx retail" in explanation
    for phrase, name in (("rainy weather", "Heavy rain"), ("snowstorm", "Snowstorm"),
                         ("strong winds", "Strong winds"), ("severe regional disruption", "Severe regional disruption")):
        question = f"How would {phrase} change the modeled delivery?"
        forecast = answer(offline_intent(question), question, records=[], shipment=SHIPMENT,
                          result={"options": options, "selected": ("USPS", "GROUND_ADVANTAGE")},
                          quotes=(), alerts={}, usps_note="", predict=Mock())
        assert f"{name} gives" in forecast and "percentage points" in forecast


def test_dashboard_shows_automatic_weather_on_the_first_submission(monkeypatch):
    point = tuple(census_points()["80202"])
    days = [date.today() + timedelta(days=offset) for offset in range(15)]
    periods = [{"date": day.isoformat(), "until": f"{day}T18:00:00-07:00",
                "period": "Daytime", "summary": "Patchy Fog", "precip": 80,
                "temperature": 18, "unit": "F", "wind": "30 mph"} for day in days]
    nights = [p | {"period": "Night", "summary": "Chance Snow", "detail": "Wind gusts as high as 45 mph.", "temperature": 28, "wind": "6 to 10 mph", "precip": 0}
              for p in periods]
    periods = [p for pair in zip(periods, nights) for p in pair]
    mock = Mock(return_value=({}, {point: {"periods": periods,
        "source": "https://api.weather.gov/gridpoints/BOU/50,60/forecast", "retrieved": "2026-12-07T15:00:00Z"}}))
    monkeypatch.setattr("app_pages.education_advisories.current_conditions", mock)
    app = AppTest.from_file(APP).run()
    next(button for button in app.button if button.label == "Analyze My Shipment").click().run()
    assert not app.exception, app.exception
    result = app.session_state["education_result"]
    first, last = next(option["window"] for option in result["options"] if option_key(option) == result["selected"])
    rows = [row for row in app.expander if "Chance Snow" in row.label]
    displayed = [row.label for row in rows]
    for row in rows:
        assert not row.proto.expanded
        assert row.caption[0].value == "Average precipitation chance 40% · Temperature 23°F · Wind 19 mph"
        assert "freezing" in row.caption[1].value
    assert displayed == [f"{day} · Chance Snow · Winds up to 30 mph · Gusts up to 45 mph" for day in days if first <= str(day) <= last]
    assert displayed
    assert any("Endpoint forecast unavailable" in item.value for item in app.info)
    assert any("Estimated shipping cost" == item.label for item in app.metric)
    mock.assert_called_once()


def test_exploring_a_carrier_and_weather_saves_the_selected_model_result():
    app = AppTest.from_file(APP).run()
    app.radio[0].set_value("Business")
    next(button for button in app.button if button.label == "Analyze My Shipment").click().run()
    app.switch_page("app_pages/ml_predictions.py").run()
    assert any(item.proto.label == "Business overview" for item in app.get("page_link"))
    original = dict(app.session_state["shipment"])
    app.button(key="rw_delivery_USPS").click().run()
    app.radio(key="rw_service_delivery_USPS").set_value(("USPS", "GROUND_ADVANTAGE")).run()
    app.radio(key="rw_weather_measure").set_value("Delay Risk").run()
    app.selectbox(key="rw_weather_scenario").set_value("Snowstorm").run()
    assert not app.exception
    assert len(app.get("vega_lite_chart")) == 1
    assert any("Snowstorm" in element.value and "modeled days" in element.value for element in app.markdown)
    next(button for button in app.button if button.label == "Save shipment decision").click().run()
    history = app.session_state["education_ephemeral_history"].records()
    assert len(history) == 1 and history[0]["service"] == "GROUND_ADVANTAGE"
    assert history[0]["weather"] == "Snowstorm" and history[0]["price"] is None
    assert app.session_state["shipment"] == original
    options = app.session_state["education_result"]["options"]
    profile = next(option for option in options if option_key(option) == ("USPS", "GROUND_ADVANTAGE"))
    assert history[0]["duration"] == pytest.approx(profile["scenarios"]["Snowstorm"]["days"])


def test_companion_prompts_remain_grounded_and_actionable():
    app = AppTest.from_file(APP).run().switch_page("app_pages/recommendations.py").run()
    next(button for button in app.button if button.label == "Are there any USPS delays?").click().run()
    assert not app.exception
    assert "status has not been checked" in app.session_state["guidance_messages"][-1][1]
    assert offline_intent("Which carrier would be faster?") == "recommendation"
    assert offline_intent("What happens if there is a snowstorm?") == "snow"
    assert offline_intent("What did I pay last time?") == "cost"


def test_recent_origin_station_and_expired_alerts():
    now = datetime(2026, 12, 7, 15, tzinfo=timezone.utc)
    stations = {"features": [{"properties": {"stationIdentifier": code}} for code in ("STALE", "RECENT")]}

    def report(hour):
        return {"properties": {"timestamp": f"2026-12-07T{hour:02}:00:00Z",
                               "temperature": {"value": 5, "unitCode": "wmoUnit:degC"},
                               "textDescription": "Light rain"}}

    opener = Mock(side_effect=[BytesIO(json.dumps(item).encode()) for item in (stations, report(5), report(14))])
    observation = fetch_observation((34.1, -118.1), opener=opener, now=now)
    assert (observation["station"], observation["temp"]) == ("RECENT", 41)
    assert active_items({"alerts": [{"expires": stamp} for stamp in (
        "2026-12-07T15:00:00Z", "2026-12-07T16:00:00Z")]}, now=now) == [
        {"expires": "2026-12-07T16:00:00Z"}]


def test_dashboard_keeps_model_when_shipment_is_beyond_forecast(monkeypatch):
    day = date.today().isoformat()
    forecast = {"periods": [{"date": day, "until": day + "T18:00:00-07:00"}]}
    origin, destination = (tuple(census_points()[zip_code]) for zip_code in ("90210", "80202"))
    monkeypatch.setattr("app_pages.education_advisories.current_conditions",
                        Mock(return_value=({}, {origin: forecast, destination: forecast})))
    app = AppTest.from_file(APP).run()
    app.date_input[0].set_value(date.today() + timedelta(days=14))
    next(button for button in app.button if button.label == "Analyze My Shipment").click().run()
    assert not app.exception
    assert any("shipping date is outside" in item.value for item in app.info)
    assert any("arrival window is outside" in item.value for item in app.info)
    assert app.get("deck_gl_json_chart")
    assert len(app.metric) == 4
