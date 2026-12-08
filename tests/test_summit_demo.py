import json
from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.education.analytics import history_facts, observed_export
from src.education.demo_history import DEMO_FILE, change_demo, generate_demo, new_demo_history
from src.education.history import History
from src.education.tracking import mark_delivered, tracking_records

APP = Path(__file__).resolve().parents[1] / "app.py"


def test_demo_bundle_reproducible_and_isolated():
    fixture = json.loads(DEMO_FILE.read_text())
    assert generate_demo() == fixture
    assert len(fixture["shipments"]) == 248
    assert len({row["id"] for row in fixture["shipments"]}) == 248
    assert {row["shipment"]["shipping_date"][:7] for row in fixture["shipments"]} == {
        f"2026-{month:02}" for month in range(6, 13)
    }
    real = History("actual")
    with pytest.raises(ValueError, match="Invalid RouteWise history export"):
        real.import_json(DEMO_FILE.read_bytes())
    assert not real.records()
    ordinary = {"shipment": {"origin_zip": "90210"}, "carrier_quotes": ["test quote"]}
    state = dict(ordinary, education_ephemeral_history=real)
    change_demo(state, "load", "first")
    records = state["summit_history"].records()
    state["shipment"] = {"origin_zip": "00000"}
    state["summit_history"].save(records[0] | {"id": None})
    assert len(state["summit_history"].records()) == 249
    change_demo(state, "reset", "second")
    assert state["summit_history"].records() == records
    change_demo(state, "exit", None)
    assert state == ordinary | {"education_ephemeral_history": real}


def test_tracking_feedback_does_not_mutate_prediction_or_export_demo():
    store = new_demo_history("demo")
    records = store.records()
    events = tracking_records(store)
    facts = history_facts(records, events)
    assert not observed_export(store, records, facts, permitted=True)
    parcel = next(item for item in events if {event["status"] for event in item["events"]} == {"Accepted", "In transit"})
    before = next(row for row in records if row["id"] == parcel["shipment_id"])
    mark_delivered(store, parcel["id"], "2026-12-08T10:42:00-07:00")
    after = next(row for row in store.records() if row["id"] == before["id"])
    for key in ("duration", "delay_risk", "original_price_estimate", "modeled_arrival_window"):
        assert after[key] == before[key]
    [fact] = history_facts([after], tracking_records(store))
    assert fact["completed"] and fact["actual_days"] > 0
    assert fact["absolute_error"] == abs(fact["signed_error"])
    assert isinstance(fact["interval_covered"], bool)
    assert [event["source"] for item in tracking_records(store) if item["id"] == parcel["id"]
            for event in item["events"]] == ["Fictional demo event"] * 3


def test_history_demo_shows_metrics_and_new_shipment_and_resets():
    app = AppTest.from_file(APP, default_timeout=20).run()
    app.switch_page("app_pages/business_analytics.py").run()
    next(button for button in app.button if button.label == "Load Demo History").click().run()
    assert not app.exception
    assert next(metric.value for metric in app.metric if metric.label == "Shipments") == "248"
    assert next(metric.value for metric in app.metric if metric.label == "Completed deliveries") == "240"
    app.multiselect(key="rw_history_destinations").set_value(["CO"]).run()
    assert 16 < int(next(metric.value for metric in app.metric if metric.label == "Shipments")) < 248
    app.switch_page("app_pages/shipment_input.py").run()
    app.date_input[1].set_value(date.today())
    next(button for button in app.button if button.label == "Analyze My Shipment").click().run()
    app.switch_page("app_pages/ml_predictions.py").run()
    next(button for button in app.button if button.label == "Save shipment decision").click().run()
    assert not app.exception and app.success
    app.switch_page("app_pages/business_analytics.py").run()
    assert len(app.session_state["summit_history"].records()) == 249
    next(button for button in app.button if button.label == "Reset Demo History").click().run()
    assert len(app.session_state["summit_history"].records()) == 248
    next(button for button in app.button if button.label == "Exit Demo Mode").click().run()
    assert not app.exception
    assert not app.session_state["education_ephemeral_history"].records()
