from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from src.education.advisories import USPS_SOURCE
from src.education.analytics import shipment_facts
from src.education.assistant import answer, offline_intent
from src.education.geography import reference, resolve_state, states_for
from src.education.history import History
from src.education.tracking import (
    TRACKING_LINKS, ManualTracking, add_tracking, append_events, detect_carrier, import_events, tracking_records,
    transit_events,
)

APP = Path(__file__).resolve().parents[1] / "app.py"


def click(app, label):
    next(button for button in app.button if button.label == label).click().run()
    assert not app.exception, app.exception


def test_reference_distinguishes_supported_ambiguous_and_unlisted_zips():
    assert resolve_state("90210") == "CA"
    assert resolve_state("80202") == "CO"
    assert resolve_state("66083") == "KS"
    assert resolve_state("00000") is None
    postal, states = next((code, states) for code, states in reference().items() if len(states) > 1)
    assert states_for(postal) == tuple(states)
    assert resolve_state(postal) is None
    assert resolve_state(postal, states[0]) == states[0]
    assert resolve_state(postal, "ZZ") is None
    assert resolve_state("90210", "CO") == "CA"


def test_dashboard_qualifies_unsupported_zip_and_never_substitutes_state():
    app = AppTest.from_file(APP).run()
    app.text_input[0].set_value("66083")
    click(app, "Analyze My Shipment")
    assert not app.metric
    assert "outside the synthetic model" in app.info[0].value


def test_dashboard_model_error_still_offers_manual_comparison(monkeypatch):
    monkeypatch.setattr("app_pages.education_prediction.evaluate_shipment", Mock(side_effect=ValueError("Synthetic model error")))
    app = AppTest.from_file(APP).run()
    click(app, "Analyze My Shipment")
    assert "Synthetic model error" in app.error[0].value
    assert not app.metric


def test_tracking_formats_import_and_owner_boundary(tmp_path):
    assert detect_carrier("1Z999AA10123456784") == "UPS"
    assert detect_carrier("AA123456789US") == "USPS"
    assert detect_carrier("123456789012") is None
    assert ManualTracking().events("UPS", "1Z999AA10123456784") == ()
    alice = History("alice", tmp_path / "private.sqlite3")
    bob = History("bob", tmp_path / "private.sqlite3")
    add_tracking(alice, "1Z999AA10123456784", "UPS")
    [saved] = tracking_records(alice)
    assert not tracking_records(bob)
    events = import_events("2025-01-01T12:00:00Z,Accepted\n2025-01-03T18:00:00Z,Delivered")
    with pytest.raises(ValueError, match="unavailable"):
        append_events(bob, saved["id"], events)
    append_events(alice, saved["id"], events * 2)
    recorded = tracking_records(alice)[0]["events"]
    assert len(recorded) == 2 and {event["source"] for event in recorded} == {"User-reported"}
    assert transit_events(recorded)[2] == 2.25
    assert not tracking_records(bob)


def test_actual_metrics_never_derive_from_simulation_or_quote():
    events = import_events("2025-01-01T12:00:00Z,Accepted\n2025-01-03T18:00:00Z,Delivered")
    record = {
        "id": "example", "actual_delivery": None, "commitment_at": None, "duration": 9, "price": 12,
        "price_basis": "User-entered quote", "carrier": "UPS", "service": "GROUND",
        "shipment": {"shipping_date": "2025-01-01"},
    }
    tracking = [{"shipment_id": "example", "carrier": "UPS", "events": events}]
    facts = shipment_facts(record, [])
    assert not facts["completed"] and facts["actual_days"] is None and facts["on_time"] is None and facts["paid"] is None
    facts = shipment_facts(record, tracking)
    assert facts["completed"] and facts["actual_days"] == 2.25 and facts["modeled_days"] == 9
    assert facts["on_time"] is None
    late = shipment_facts(record | {"commitment_at": "2025-01-02T18:00:00Z"}, tracking)
    assert late["on_time"] is False
    assert shipment_facts(record | {"price_basis": "User-recorded payment"}, tracking)["paid"] == 12
    impossible = import_events("2025-01-05T12:00:00Z,Accepted\n2025-01-03T18:00:00Z,Delivered")
    assert transit_events(impossible) == (None, None, None)


def test_offline_tracking_and_actual_transit_tools_use_recorded_evidence():
    events = import_events("2025-01-01T12:00:00Z,Accepted\n2025-01-03T18:00:00Z,Delivered")
    record = {
        "id": "example", "actual_delivery": None, "commitment_at": None, "duration": 9, "price": 12,
        "price_basis": "User-recorded payment", "carrier": "UPS", "service": "GROUND",
        "shipment": {"shipping_date": "2025-01-01"},
    }
    tracking = [{"shipment_id": "example", "number": "1Z999AA10123456784", "carrier": "UPS",
                 "events": events[::-1]}]
    empty_tracking = {"shipment_id": None, "number": "123456789012", "carrier": "FEDEX", "events": []}
    context = dict(records=[record], shipment=None, result=None, quotes=(), alerts={}, usps_note="",
                   predict=Mock(), tracking=tracking)
    for question, expected in (
        ("How long did my last shipment actually take?", "2.2 days"),
        ("Which carrier have I used most often?", "UPS"),
        ("What have I spent on UPS shipments?", "$12.00"),
        ("What's my latest tracking scan?", "User-reported"),
    ):
        report = answer(offline_intent(question), question, **context)
        assert expected in report
        assert tracking[0]["number"] not in report
    context["tracking"] = [empty_tracking, *tracking]
    report = answer("tracking", "What's my latest scan?", **context)
    assert "Delivered" in report and "6784" in report


@pytest.mark.parametrize("question", (
    "Is USPS experiencing delayed shipping?",
    "Are USPS packages running late?",
    "Are there USPS delivery delays today?",
    "Is the postal service experiencing problems?",
    "Are there disruptions affecting USPS?",
))
def test_usps_delay_questions_use_advisories_without_inventing_live_status(question):
    assert offline_intent(question) == "usps"
    response = answer("usps", question, records=[], shipment=None, result=None, quotes=(), alerts={},
                      usps_note="Delays reported by a viewer.", predict=Mock())
    assert "Current USPS service status has not been checked." in response
    assert USPS_SOURCE in response
    assert "unverified" in response


def test_usps_status_does_not_override_tracking_or_synthetic_questions():
    assert offline_intent("What is my USPS tracking status?") == "tracking"
    assert offline_intent("Which modeled USPS service has the lowest delay risk?") == "lowest_risk"


@pytest.mark.parametrize(("carrier", "number"), (
    ("USPS", "AA123456789US"),
    ("UPS", "1Z999AA10123456784"),
    ("FEDEX", "123456789012"),
))
def test_saved_tracking_number_has_local_copy_and_generic_carrier_link(carrier, number):
    app = AppTest.from_file(APP).run().switch_page("app_pages/business_analytics.py").run()
    next(item for item in app.text_input if item.label == "Tracking number").set_value(number).run()
    next(item for item in app.selectbox if item.label == "Confirm carrier").set_value(carrier)
    click(app, "Save tracking number")
    link = next(item for item in app.get("link_button") if item.proto.label == "Open official carrier tracking")
    assert link.proto.url == TRACKING_LINKS[carrier]
    assert number not in link.proto.url
    [clipboard] = app.get("iframe")
    assert "Copy Tracking Number" in clipboard.proto.srcdoc
    assert f'value="{number}"' in clipboard.proto.srcdoc


def test_tracking_ui_saves_unverified_events_and_shows_official_link():
    app = AppTest.from_file(APP).run().switch_page("app_pages/business_analytics.py").run()
    next(item for item in app.text_input if item.label == "Tracking number").set_value("1Z999AA10123456784").run()
    assert next(item for item in app.selectbox if item.label == "Confirm carrier").value == "UPS"
    click(app, "Save tracking number")
    assert any(info.value.startswith("No events recorded") for info in app.info)
    timestamp = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    next(item for item in app.text_input if item.label == "Event timestamp (ISO with time zone)").set_value(timestamp)
    next(item for item in app.selectbox if item.label == "Event status").set_value("Accepted")
    click(app, "Record event")
    assert any("User-reported" in str(table.value) for table in app.table)
    timeline = next(item.value for item in app.markdown if 'aria-label="Recorded tracking timeline"' in item.value)
    assert "<strong>Accepted</strong>" in timeline and "<strong>In transit</strong>" not in timeline
    next(item for item in app.text_area if item.label == "Paste timestamp,status rows").set_value(
        f"{timestamp},Out for delivery\n{timestamp},Delivered"
    )
    click(app, "Import events")
    assert any("Out for delivery" in str(table.value) and "Delivered" in str(table.value) for table in app.table)

    next(item for item in app.text_input if item.label == "Tracking number").set_value("AA123456789US").run()
    next(item for item in app.selectbox if item.label == "Confirm carrier").set_value("USPS")
    click(app, "Save tracking number")
    [clipboard] = app.get("iframe")
    assert 'value="AA123456789US"' in clipboard.proto.srcdoc
    assert any(info.value.startswith("No events recorded") for info in app.info)


def test_weather_failure_stays_separate_from_predictions(monkeypatch):
    monkeypatch.setattr("app_pages.education_advisories.current_alerts", Mock(side_effect=OSError("offline")))
    app = AppTest.from_file(APP).run()
    click(app, "Analyze My Shipment")
    app.switch_page("app_pages/ml_predictions.py").run()
    click(app, "Check NOAA / National Weather Service alerts")
    assert len(app.metric) == 4
    assert any("NWS alerts were unavailable" in info.value for info in app.info)
