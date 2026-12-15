import json
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock
from urllib.error import URLError

import pytest
from streamlit.testing.v1 import AppTest

from src.education.advisories import fetch_alerts, fresh
from src.education.assistant import answer, offline_intent
from src.education.history import History, similar
from src.education.openai_intent import classify
from src.education.prediction import SOURCE, model_comparison, recommendation
from src.us_simulation.lab import MANIFEST_DIGEST, load_simulation

APP = Path(__file__).resolve().parents[1] / "app.py"
SHIPMENT = {
    "origin_zip": "90210", "destination_zip": "80202", "weight": 2.0,
    "length": 14.0, "width": 10.0, "height": 8.0, "mode": "Personal",
    "shipping_date": date.today(), "priority": "Fastest",
}


def record(**values):
    return {
        "shipment": SHIPMENT | {"shipping_date": SHIPMENT["shipping_date"].isoformat()},
        "origin_state": "CA", "destination_state": "CO", "carrier": "USPS", "service": "GROUND_ADVANTAGE",
        "weather": "Snowstorm", "duration": 4.5, "delay_risk": 0.3, "price": 12.25,
        "price_basis": "User-recorded payment", "model": MANIFEST_DIGEST, "source": SOURCE,
        **values,
    }


def select_button(app, label):
    button = next(item for item in app.button if item.label == label)
    button.click().run()
    assert not app.exception, app.exception


def test_prediction_reuses_bundle_for_current_calendar_and_all_carriers():
    models, _ = load_simulation()
    options = model_comparison(models, SHIPMENT, "CA", "CO", ("USPS", "GROUND_ADVANTAGE"), "Snowstorm")
    assert {item["carrier"] for item in options} == {"USPS", "UPS", "FEDEX"}
    assert all(item["proxy_date"].startswith("2025") for item in options)
    assert all(item["window"][0] >= SHIPMENT["shipping_date"].isoformat() for item in options)
    assert all(item["normal"]["days"] < item["scenario"]["days"] for item in options)
    winner, explanation = recommendation(options, (), SHIPMENT, None)
    assert winner in options and "modeled" in explanation
    winner, explanation = recommendation(options, (), SHIPMENT | {"priority": "Cheapest"}, None)
    assert winner is None and "user-entered prices" in explanation
    assert recommendation(options, (), SHIPMENT, 0)[0] is None


@pytest.mark.parametrize("updates, origin", [({"origin_zip": "X"}, "CA"), ({"weight": 45}, "CA"), ({}, None)])
def test_prediction_rejects_invalid_or_unsupported_inputs(updates, origin):
    models, _ = load_simulation()
    with pytest.raises(ValueError):
        model_comparison(models, SHIPMENT | updates, origin, "CO", ("USPS", "GROUND_ADVANTAGE"), "Clear")


def test_history_persists_per_identity_and_imports_only_known_fields(tmp_path):
    path = tmp_path / "history.sqlite3"
    alice = History("alice", path)
    alice.save(record(untrusted="must be dropped"))
    saved, = History("alice", path).records()
    assert saved["price_basis"] == "User-recorded payment"
    assert "untrusted" not in saved
    bob = History("bob", path)
    assert not bob.records()
    bob.import_json(alice.export_json().encode())
    assert bob.records() == [saved]
    bob.save(saved | {"price": 99})
    assert alice.records()[0]["price"] == 12.25
    assert bob.records()[0]["price"] == 99
    imported = json.loads(alice.export_json())
    imported["shipments"][0]["delay_risk"] = 1.2
    with pytest.raises(ValueError, match="Invalid RouteWise"):
        bob.import_json(json.dumps(imported).encode())
    assert len(bob.records()) == 1


def test_similarity_uses_dimensions_and_weight_and_cost_answers_are_grounded():
    large = record(shipment=record()["shipment"] | {"weight": 12, "length": 24}, price=35.25)
    matching = record()
    assert similar([large, matching], SHIPMENT)[0] == matching
    context = dict(records=[matching], shipment=SHIPMENT, result=None, quotes=(),
                   alerts={}, usps_note="", predict=Mock())
    assert offline_intent("Which carrier did I use last time for a package this size?") == "similar"
    assert offline_intent("What did I pay to ship to Colorado?") == "cost"
    text = answer("cost", "What did I pay to ship to Colorado?", **context)
    assert "80202" in text and "$12.25" in text and "User-recorded payment" in text
    assert "No matching record" in answer("cost", "What did I pay to ship to New York?", **context)
    assert "Current USPS service status has not been checked." in answer("usps", "Any USPS disruptions?", **context)


def test_nws_source_freshness_and_failure():
    now = datetime(2025, 1, 3, tzinfo=timezone.utc)
    feature = {"properties": {"event": "Winter Storm Warning", "areaDesc": "Example county",
                              "description": "Snow expected.", "sent": now.isoformat(),
                              "expires": (now + timedelta(hours=1)).isoformat()}}
    opener = Mock(return_value=BytesIO(json.dumps({"features": [feature]}).encode()))
    data = fetch_alerts("CO", opener=opener, now=now)
    request = opener.call_args.args[0]
    assert request.full_url == "https://api.weather.gov/alerts/active?area=CO"
    assert data["alerts"][0]["issued"] == now.isoformat()
    assert data["alerts"][0]["area"] == "Example county"
    assert fresh(data, now) and not fresh(data, now + timedelta(minutes=11))
    with pytest.raises(URLError):
        fetch_alerts("CO", opener=Mock(side_effect=URLError("offline")), now=now)


def test_ai_requires_approval_limits_attempts_and_returns_only_a_tool_intent(tmp_path):
    transport = Mock(return_value={"output": [{"content": [
        {"type": "output_text", "text": '{"intent":"cost"}'},
    ]}]})
    settings = dict(key="fixture-only", ledger=tmp_path / "budget.sqlite3", cap=1, transport=transport)
    assert classify("What did I pay?", approved=False, **settings) is None
    transport.assert_not_called()
    assert classify("What did I pay?", approved=True, **settings) == "cost"
    assert classify("Try again", approved=True, **settings) is None
    transport.assert_called_once()
    assert transport.call_args.args[1]["store"] is False
    assert "shipment_history" not in json.dumps(transport.call_args.args[1])


def test_interactive_shipment_prediction_save_and_offline_assistant(monkeypatch):
    for key in ("ROUTEWISE_AI_ENABLED", "OPENAI_API_KEY", "ROUTEWISE_HISTORY_DB"):
        monkeypatch.delenv(key, raising=False)
    app = AppTest.from_file(APP).run()
    app.text_input[0].set_value("90210")
    select_button(app, "Analyze My Shipment")
    assert app.title[0].value == "Delivery Dashboard"
    app.switch_page("app_pages/ml_predictions.py").run()
    assert all("Confirm " not in selector.label for selector in app.selectbox)
    assert len(app.dataframe[0].value) == 6
    assert app.selectbox(key="rw_weather_scenario").options == [
        'Clear', 'Heavy rain', 'Snowstorm', 'Strong winds', 'Severe regional disruption',
    ]
    assert {item["carrier"] for item in app.session_state["education_result"]["options"]} == {"USPS", "UPS", "FEDEX"}
    assert any("Educational model estimate" in item.value for item in app.caption)
    notes = next(panel for panel in app.expander if panel.label == "How RouteWise Calculates This")
    assert any("Synthetic-data simulation" in item.value for item in notes.markdown)
    assert not notes.table and not notes.dataframe
    assert any("Ridge regression" in item.value for item in notes.markdown)
    assert any("calibrated logistic regression" in item.value for item in notes.markdown)
    assert len(app.metric) == 4
    assert any("Illustrative arrival" in item.value for item in app.markdown)
    app.switch_page("app_pages/ml_predictions.py").run()
    app.radio(key="delivery_section").set_value("Carrier quotes").run()
    assert any(expander.label == "Add an Actual Carrier Quote" for expander in app.expander)
    assert "Origin ZIP: 90210" in app.code[0].value
    assert any("No quotes saved" in item.value for item in app.markdown)
    app.radio(key="delivery_section").set_value("Shipping decision").run()
    assert app.dataframe[0].value["Rank"].tolist() == ["1", "2", "3", "4", "5", "6"]
    assert set(app.dataframe[0].value["Comparable price (user-entered)"]) == {"Unknown"}
    app.switch_page("app_pages/ml_predictions.py").run()
    assert app.title[0].value == "Delivery Dashboard"
    price = next(item for item in app.number_input if item.label == "Actual price paid (USD), if known")
    price.set_value(12.25)
    select_button(app, "Save shipment decision")
    assert app.success
    app.switch_page("app_pages/recommendations.py").run()
    for question, expected in (
        ("What did I pay to ship to Colorado?", "$12.25"),
        ("How would a snowstorm change this prediction?", "Synthetic result"),
        ("Is USPS experiencing service disruptions?", "Current USPS service status has not been checked."),
    ):
        app.chat_input[0].set_value(question).run()
        assert not app.exception, app.exception
        assert expected in app.session_state["guidance_messages"][-1][1]
    assert any("https://about.usps.com/newsroom/service-alerts/" in item.value for item in app.markdown)
    app.switch_page("app_pages/business_analytics.py").run()
    assert not app.exception
    assert app.title[0].value == "My Shipments"
    assert [tab.label for tab in app.tabs] == ["Overview", "Tracking"]
    assert any(metric.label == "Recorded spend" and metric.value == "$12.25" for metric in app.metric)
    assert any(metric.label == "Avg. actual transit" and metric.value == "—" for metric in app.metric)


def test_cheapest_recommendation_is_limited_to_matching_confirmed_quotes():
    from src.carrier_quotes import ESTIMATE_TYPES, GUARANTEES, create_quote

    models, _ = load_simulation()
    options = model_comparison(models, SHIPMENT, "CA", "CO", ("USPS", "GROUND_ADVANTAGE"), "Clear")
    values = dict(
        complete_total=True, shipping_date=SHIPMENT["shipping_date"], obtained=date.today(),
        guarantee=GUARANTEES[0], estimate_type=ESTIMATE_TYPES[0], shipment=SHIPMENT,
        package_confirmed=True, pricing_tier="Retail", tender="Drop-off",
        destination_type="Residential", discounts="None", surcharges="None",
    )
    quotes = (
        create_quote(carrier="USPS", service="USPS Ground Advantage", total_text="11.00", **values),
        create_quote(carrier="UPS", service="Ground", total_text="9.00", **values),
    )
    winner, explanation = recommendation(options, quotes, SHIPMENT | {"priority": "Cheapest"}, None)
    assert winner["carrier"] == "UPS"
    assert "Other services lack a comparable price" in explanation
