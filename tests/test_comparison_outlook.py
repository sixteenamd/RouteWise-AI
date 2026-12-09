from datetime import timedelta
from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.education.prediction import recommendation
from src.education.precision_pricing import precise_estimate
from src.education.pricing import option_estimate, price_label

APP = Path(__file__).resolve().parents[1] / "app.py"


def analyze(app):
    next(button for button in app.button if button.label == "Analyze My Shipment").click().run()
    app.switch_page("app_pages/ml_predictions.py").run()
    assert not app.exception


def outlook(app):
    return next(item.value for item in app.markdown if 'class="rw-outlook"' in item.value)


def prices(app):
    return next(item.value for item in app.markdown if 'class="rw-outlook-prices"' in item.value)


def test_outlook_reacts_to_shipment_deadline_and_unavailable_prices(monkeypatch):
    def remove_prices_for_changed_shipment(shipment, carrier, service):
        return precise_estimate(shipment, carrier, service) if shipment["weight"] == 8 else None

    monkeypatch.setattr("src.education.prediction.precise_estimate", remove_prices_for_changed_shipment)
    app = AppTest.from_file(APP, default_timeout=20).run()
    analyze(app)
    assert "Cost &amp; Delivery Outlook" in outlook(app)
    app.radio(key="rw_priority_delivery").set_value("Cheapest").run()
    assert "Shipping Cost Outlook" in outlook(app)
    estimate = option_estimate(app.session_state["education_result"]["options"][0])
    displayed = price_label(estimate)
    assert displayed in prices(app)
    if estimate:
        assert "leads within USPS retail postage" in outlook(app)
        assert "prevent an overall Cheapest result" in outlook(app)

    shipping = app.session_state["shipment"]["shipping_date"]
    app.date_input(key="rw_delivery_deadline_delivery").set_value(shipping).run()
    assert "No likely deadline match" in outlook(app)
    assert "No modeled service is likely" in outlook(app)
    assert prices(app).count('<th scope="row">') == 6
    assert any("Same-day request" in item.value for item in app.caption)
    app.radio(key="rw_priority_delivery").set_value("Fastest").run()
    result = app.session_state["education_result"]
    _, reason = recommendation(result["options"], [], result["shipment"], result["speed"])
    assert "Delivery Time Outlook" in outlook(app) and reason in outlook(app)
    app.date_input(key="rw_delivery_deadline_delivery").set_value(shipping + timedelta(days=14)).run()
    assert f"Requested date {(shipping + timedelta(days=14)):%b %d}: likely to meet deadline." in outlook(app)
    app.date_input(key="rw_delivery_deadline_delivery").set_value(None).run()
    app.radio(key="rw_priority_delivery").set_value("Cheapest").run()

    app.switch_page("app_pages/shipment_input.py").run()
    next(field for field in app.number_input if "weight" in field.label.lower()).set_value(12)
    analyze(app)
    assert "No overall cheapest established" in outlook(app)
    assert prices(app).count("No price evidence for this shipment") == 6
    assert prices(app).count(">Unavailable</td>") == 6


def test_outlook_does_not_invent_an_unavailable_delivery_estimate():
    app = AppTest.from_string("""
from app_pages.premium_comparison import render_comparison_outlook

service = {"carrier": "UPS", "service": "GROUND", "normal": {}, "window": None}
render_comparison_outlook(
    {"shipment": {"priority": "Fastest"}, "options": [service], "speed": None},
    [], {}, service, "Delivery estimate unavailable."
)
""").run()
    assert not app.exception
    assert "Delivery Time Outlook" in outlook(app)
    assert any(item.value == "Illustrative arrival unavailable" for item in app.caption)
    assert not any("modeled days" in item.value for item in app.caption)
