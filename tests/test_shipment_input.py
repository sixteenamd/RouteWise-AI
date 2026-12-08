from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"


def test_shipment_form_loads_with_defaults():
    app = AppTest.from_file(APP).run()

    assert not app.exception
    assert app.title[0].value == "Shipment Planner"
    assert app.radio[0].value == "Personal"
    assert [field.value for field in app.text_input] == ["90210", "80202"]
    assert [field.value for field in app.number_input] == [8.0, 14.0, 10.0, 8.0]
    assert app.date_input[0].value == date.today()
    assert app.selectbox[0].value == "Balanced"


def test_invalid_form_stays_on_shipment_input_without_saving():
    app = AppTest.from_file(APP).run()
    app.text_input[0].set_value("123")
    app.number_input[0].set_value(0.0)
    app.button[0].click().run()

    assert not app.exception
    assert app.title[0].value == "Shipment Planner"
    assert len(app.error) == 2
    assert "shipment" not in app.session_state


def test_valid_form_saves_and_opens_delivery_dashboard():
    app = AppTest.from_file(APP).run()
    app.radio[0].set_value("Business")
    app.text_input[1].set_value("01234")
    app.selectbox[0].set_value("Fastest")
    app.button[0].click().run()

    assert not app.exception
    assert app.session_state["shipment"] == {
        "mode": "Business",
        "origin_zip": "90210",
        "destination_zip": "01234",
        "weight": 8.0,
        "length": 14.0,
        "width": 10.0,
        "height": 8.0,
        "shipping_date": date.today(),
        "priority": "Fastest",
    }
    assert app.title[0].value == "Delivery Dashboard"
    assert "Destination ZIP: 01234" in app.code[0].value

    app.switch_page("app_pages/shipment_input.py").run()
    assert app.title[0].value == "Shipment Planner"
    assert app.text_input[1].value == "01234"


def test_delivery_dashboard_gives_access_to_official_calculators_without_a_saved_shipment():
    app = AppTest.from_file(APP).run().switch_page("app_pages/ml_predictions.py").run()
    assert app.title[0].value == "Delivery Dashboard"
    app.radio(key="delivery_section").set_value("Carrier quotes").run()
    assert not app.exception
    assert "Live carrier quotes" in app.info[0].value
    assert any(panel.label == "Official carrier calculators" for panel in app.expander)
