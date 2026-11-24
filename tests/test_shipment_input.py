from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"


def test_shipment_form_loads_with_defaults():
    app = AppTest.from_file(APP).run()

    assert not app.exception
    assert app.title[0].value == "Shipment Input"
    assert app.radio[0].value == "Personal"
    assert [field.value for field in app.text_input] == ["66083", "80202"]
    assert [field.value for field in app.number_input] == [8.0, 14.0, 10.0, 8.0]
    assert app.date_input[0].value == date.today()
    assert app.selectbox[0].value == "Balanced"


def test_invalid_form_stays_on_shipment_input_without_saving():
    app = AppTest.from_file(APP).run()
    app.text_input[0].set_value("123")
    app.number_input[0].set_value(0.0)
    app.button[0].click().run()

    assert not app.exception
    assert app.title[0].value == "Shipment Input"
    assert len(app.error) == 2
    assert "shipment" not in app.session_state


def test_valid_form_saves_and_opens_carrier_comparison():
    app = AppTest.from_file(APP).run()
    app.radio[0].set_value("Business")
    app.text_input[1].set_value("01234")
    app.selectbox[0].set_value("Fastest")
    app.button[0].click().run()

    assert not app.exception
    assert app.session_state["shipment"] == {
        "mode": "Business",
        "origin_zip": "66083",
        "destination_zip": "01234",
        "weight": 8.0,
        "length": 14.0,
        "width": 10.0,
        "height": 8.0,
        "shipping_date": date.today(),
        "priority": "Fastest",
    }
    assert app.title[0].value == "Carrier Rate Comparison"
    assert "Live carrier quotes" in app.info[0].value
    assert "01234" in app.table[0].value["Value"].tolist()

    app.switch_page("app_pages/shipment_input.py").run()
    assert app.title[0].value == "Shipment Input"
    assert app.text_input[1].value == "01234"


@pytest.mark.parametrize(
    ("page", "title"),
    [
        ("carrier_rates", "Carrier Rate Comparison"),
        ("ml_predictions", "ML Cost Predictions"),
        ("recommendations", "AI Recommendations"),
        ("business_analytics", "Business Analytics"),
    ],
)
def test_placeholder_page_is_registered(page, title):
    app = AppTest.from_file(APP).run()
    app.switch_page(f"app_pages/{page}.py").run()

    assert not app.exception
    assert app.title[0].value == title
    assert "Coming Soon" in app.info[0].value
