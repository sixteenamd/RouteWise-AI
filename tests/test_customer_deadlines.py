from datetime import date, datetime, timedelta, timezone

import pytest
from streamlit.testing.v1 import AppTest

from scripts.build_deadline_extension import customer_request, label_outcome
from src.carrier_quotes import ESTIMATE_TYPES, GUARANTEES, create_quote
from src.education.assistant import answer, offline_intent
from src.education.deadline import LIKELY, UNCERTAIN, UNKNOWN, UNLIKELY, assess_deadline
from src.education.prediction import evaluate_shipment, price_matches, recommendation
from src.us_simulation.lab import load_public_simulation
from src.validation import validate_shipment

SHIPMENT = dict(
    origin_zip="90210", destination_zip="80202", weight=8.0, length=14.0, width=10.0, height=8.0,
    mode="Personal", shipping_date=date.today(), priority="Balanced",
)


@pytest.fixture(scope="module")
def options():
    models, _ = load_public_simulation()
    return evaluate_shipment(models, SHIPMENT, "CA", "CO")


def quote(carrier, service, total):
    return create_quote(
        carrier=carrier, service=service, total_text=total, complete_total=True, shipping_date=SHIPMENT["shipping_date"],
        obtained=date.today(), guarantee=GUARANTEES[0], estimate_type=ESTIMATE_TYPES[0], shipment=SHIPMENT,
        package_confirmed=True, pricing_tier="Retail", tender="Drop-off",
        destination_type="Residential", discounts="None", surcharges="None",
    )


@pytest.mark.parametrize("offset", [0, 1, 2, 3, 5, 7, 14, None])
def test_standard_shipment_with_optional_deadline(options, offset):
    wanted = SHIPMENT["shipping_date"] + timedelta(days=offset) if offset is not None else None
    shipment = SHIPMENT | {"deliver_by": wanted}
    assert not validate_shipment(shipment)
    assert len(options) == 6
    for priority in ("Cheapest", "Fastest", "Balanced"):
        values = shipment | {"priority": priority}
        winner, reason = recommendation(options, (), values, None)
        if wanted is None:
            assert (winner, reason) == recommendation(options, (), SHIPMENT | {"priority": priority}, None)
        elif priority == "Fastest":
            assert winner["scenario"]["days"] == min(item["scenario"]["days"] for item in options)
            assert "Requested date" in reason
        elif winner:
            assert assess_deadline(winner["window"], wanted)[0] == LIKELY
        elif not any(assess_deadline(item["window"], wanted)[0] == LIKELY for item in options):
            assert "No modeled service is likely" in reason
            assert "Closest modeled alternative" in reason


@pytest.mark.parametrize(("window", "date_value", "expected"), [
    (["2026-12-25", "2026-12-28"], date(2026, 12, 28), (LIKELY, 0)),
    (["2026-12-25", "2026-12-28"], date(2026, 12, 26), (UNCERTAIN, -2)),
    (["2026-12-25", "2026-12-28"], date(2026, 12, 24), (UNLIKELY, -4)),
    (None, date(2026, 12, 25), (UNKNOWN, None)),
])
def test_interval_thresholds_include_holidays_and_weekends(window, date_value, expected):
    assert assess_deadline(window, date_value) == expected


def test_invalid_dates_and_zip_are_rejected():
    shipping = SHIPMENT["shipping_date"]
    assert validate_shipment(SHIPMENT | {"deliver_by": shipping - timedelta(days=1)})
    assert validate_shipment(SHIPMENT | {"deliver_by": "Friday"})
    assert validate_shipment(SHIPMENT | {"destination_zip": "bad", "deliver_by": shipping})
    assert not validate_shipment(SHIPMENT | {"deliver_by": shipping + timedelta(days=60)})


def test_deadline_keeps_entered_quote_but_incomplete_price_can_block_cheapest(options):
    quotes = [quote("UPS", "Ground", "12.00")]
    later = SHIPMENT | {"deliver_by": SHIPMENT["shipping_date"] + timedelta(days=14), "priority": "Cheapest"}
    assert price_matches(options, quotes, later) == price_matches(options, quotes, SHIPMENT)
    assert price_matches(options, quotes, later)[("UPS", "GROUND")][1] == 12
    winner, reason = recommendation(options, quotes, later, None)
    assert winner is None and "cannot be ranked together" in reason


def test_dataset_local_deadline_cutoff_and_censored_labels():
    accepted = datetime(2025, 1, 2, 16, tzinfo=timezone.utc)
    ship_day, offset, zone = customer_request("shipment-id", accepted, "CO", 271828)
    assert (ship_day, offset, zone) == customer_request("shipment-id", accepted, "CO", 271828)
    requested = ship_day + timedelta(days=3)
    cutoff = datetime(2025, 1, 6, 7, tzinfo=timezone.utc)
    assert label_outcome(requested, zone, cutoff - timedelta(seconds=1), cutoff) == 1
    assert label_outcome(requested, zone, cutoff, cutoff) == 0
    assert label_outcome(requested, zone, None, cutoff - timedelta(seconds=1)) is None
    assert label_outcome(requested, zone, None, cutoff) == 0


@pytest.mark.parametrize(("question", "expected"), [
    ("Which carrier can deliver my package by Friday?", "Friday"),
    ("What is the cheapest option that meets my deadline?", "requested date"),
    ("Why is an expedited service recommended?", "destination local date"),
    ("Can I save money if I move my delivery date back two days?", "saved deadline is unchanged"),
    ("What happens if there is a snowstorm?", "Customer deadline"),
    ("Which shipments did not meet my requested delivery date?", "delivered 2025-01-03"),
])
def test_offline_assistant_answers_customer_deadline_questions(question, expected, options):
    shipment = SHIPMENT | {"deliver_by": SHIPMENT["shipping_date"] + timedelta(days=1)}
    reply = answer(offline_intent(question), question, shipment=shipment, quotes=[], alerts={}, usps_note=None, predict=None,
                   result={"options": options, "speed": None, "selected": ("USPS", "PRIORITY_MAIL")},
                   records=[{"shipment": {"deliver_by": "2025-01-02", "destination_zip": "80202"},
                             "actual_delivery": "2025-01-03", "carrier": "USPS", "service": "PRIORITY_MAIL"}])
    assert expected in reply


def test_dashboard_deadline_edit_reuses_quotes_and_saved_history(monkeypatch):
    monkeypatch.delenv("ROUTEWISE_HISTORY_DB", raising=False)
    app = AppTest.from_file("../app.py", default_timeout=20).run()
    wanted = SHIPMENT["shipping_date"] + timedelta(days=5)
    next(field for field in app.date_input if field.label == "Deliver by").set_value(wanted)
    next(button for button in app.button if button.label == "Analyze My Shipment").click().run()
    app.switch_page("app_pages/ml_predictions.py").run()
    assert not app.exception
    assert app.session_state["shipment"]["deliver_by"] == wanted
    assert "Requested delivery date" in {metric.label for metric in app.metric}
    feasibility = next(metric for metric in app.metric if metric.label == "Deadline feasibility")
    assert feasibility.value in ("Likely", "See services")
    assert len(app.dataframe[0].value) == 6
    assert "Customer deadline" in app.dataframe[0].value
    next(button for button in app.button if button.label == "Save shipment decision").click().run()
    assert app.success
    saved_quote = quote("UPS", "Ground", "12.00")
    app.session_state["carrier_quotes"] = [saved_quote]
    app.radio(key="delivery_section").set_value("Carrier quotes").run()
    assert f"Deliver by: {wanted}" in app.code[0].value
    app.radio(key="delivery_section").set_value("Shipping decision").run()
    changed = wanted + timedelta(days=2)
    next(field for field in app.date_input if field.label == "Deliver by").set_value(changed).run()
    assert not app.exception
    assert app.session_state["shipment"]["deliver_by"] == changed
    assert app.session_state["carrier_quotes"] == [saved_quote]
    assert app.session_state["education_result"]["shipment"]["deliver_by"] == changed
    app.selectbox(key="rw_weather_scenario").select("Heavy rain").run()
    selected = app.session_state["education_result"]["selected"]
    next(button for button in app.button if button.label == "Explore the Machine Learning Lab").click().run()
    app.switch_page("app_pages/machine_learning_lab.py").run()
    assert app.selectbox(key="lab_menu").value == "Compare prediction models"
    assert "lab_destination" not in app.session_state
    assert app.dataframe[0].value["Scenario"].tolist() == [
        "Clear", "Heavy rain", "Snowstorm", "Strong winds", "Severe regional disruption",
    ]
    assert len(app.dataframe[1].value) == 6
    app.selectbox(key="rw_exploration_duration_picker").set_value("random_forest").run()
    assert any(str(changed) in item.value for item in app.caption)
    next(b for b in app.button if b.label == "Return to Delivery Dashboard").click().run()
    app.switch_page("app_pages/ml_predictions.py").run()
    assert not app.exception
    assert app.radio(key="delivery_section").value == "Shipping decision"
    assert app.session_state["education_result"]["selected"] == selected
    assert app.selectbox(key="rw_weather_scenario").value == "Heavy rain"
    assert app.session_state["shipment"]["deliver_by"] == changed
    assert app.session_state["carrier_quotes"] == [saved_quote]
    next(field for field in app.date_input if field.label == "Deliver by").set_value(None).run()
    assert not app.exception
    assert "deliver_by" not in app.session_state["shipment"]
    assert app.session_state["carrier_quotes"] == [saved_quote]
    app.switch_page("app_pages/business_analytics.py").run()
    assert not app.exception
    assert any(f"Requested delivery by {wanted}" in item.value for item in app.markdown)
