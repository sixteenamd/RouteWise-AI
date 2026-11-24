from pathlib import Path

from streamlit.testing.v1 import AppTest


APP = Path(__file__).resolve().parents[1] / "app.py"


def test_form_loads_without_validation_errors():
    app = AppTest.from_file(APP).run()

    assert not app.exception
    assert not app.error
    assert [field.label for field in app.text_input] == ["Origin", "Destination"]
    assert app.number_input[0].value is None


def test_form_rejects_whitespace_origin_and_zero_weight():
    app = AppTest.from_file(APP).run()
    app.text_input[0].set_value("   ")
    app.text_input[1].set_value("Denver, CO")
    app.number_input[0].set_value(0.0)
    app.button[0].click().run()

    assert not app.exception
    assert len(app.error) == 2
    assert not app.success


def test_form_accepts_and_displays_valid_shipment():
    app = AppTest.from_file(APP).run()
    app.text_input[0].set_value(" Chicago, IL ")
    app.text_input[1].set_value(" Denver, CO ")
    app.number_input[0].set_value(12.5)
    app.button[0].click().run()

    assert not app.exception
    assert not app.error
    assert app.success[0].value == "Shipment details accepted."
    assert app.table[0].value["Value"].tolist() == ["Chicago, IL", "Denver, CO", "12.5"]
