from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.carrier_quotes import ESTIMATE_TYPES, GUARANTEES
from src.quote_parser import extract_quote

COPY = """Carrier: USPS
Service: USPS Ground Advantage
Total price: USD $12.50
Shipping date: 2026-12-01
Quote date: 2026-12-01
Transit: 2–4 calendar days
Pricing tier: Retail
Tender: Drop-off
Destination type: Residential
Discounts: None
Surcharges: Included
Required fees: All included
Cutoff: Tender before applicable cutoff
Guarantee: Money-back guaranteed
Street address: 123 Private Street
Tracking number: 123456789012345
Account: Secret Account
"""


def test_complete_paste_extracts_only_structured_fields():
    fields, issues = extract_quote(COPY)
    assert not issues
    assert fields == {
        "carrier": "USPS", "service": "Ground Advantage", "total": "12.50",
        "ship": date(2026, 12, 1), "obtained": date(2026, 12, 1),
        "estimate_type": ESTIMATE_TYPES[2], "lower": 2, "upper": 4,
        "pricing_tier": "Retail", "tender": "Drop-off", "destination_type": "Residential",
        "discounts": "None", "surcharges": "Included", "complete": True,
        "cutoff": "Tender before applicable cutoff", "guarantee": GUARANTEES[2],
    }


@pytest.mark.parametrize("text", [
    "Total: $15.25\nTotal: $17.00",
    "Total: $15.25\nTotal: CAD 18.99",
    "Base rate: $12.00\nAdjustment: $1.00",
])
def test_ambiguous_or_incomplete_prices_are_not_inferred(text):
    fields, _ = extract_quote(text)
    assert "total" not in fields
    assert "complete" not in fields


def test_named_day_units_and_estimated_date_do_not_imply_guarantee():
    fields, _ = extract_quote("Carrier: UPS\nService: Ground\nTransit: 3 business days")
    assert fields["estimate_type"] == ESTIMATE_TYPES[3]
    assert fields["lower"] == fields["upper"] == 3
    fields, _ = extract_quote("Estimated delivery date: 2026-12-03")
    assert fields["estimate_type"] == ESTIMATE_TYPES[1]
    assert "guarantee" not in fields
    fields, issues = extract_quote("Guarantee: Guaranteed\nGuarantee: Not guaranteed")
    assert "guarantee" not in fields and issues


def test_paste_confirmation_and_correction_save_without_retaining_raw_text():
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py").run()
    app.button[0].click().run()
    app.switch_page("app_pages/ml_predictions.py").run()
    app.radio(key="delivery_section").set_value("Carrier quotes").run()
    today = date.today().isoformat()
    app.text_area(key="quote_paste").set_value(COPY.replace("2026-12-01", today))
    next(button for button in app.button if button.label == "Extract quote details").click().run()
    assert not app.exception
    assert app.text_area(key="quote_paste").value == ""
    assert app.text_input(key="quote_total").value == "12.50"
    assert app.selectbox(key="quote_tender").value == "Drop-off"
    app.text_input(key="quote_total").set_value("13.00")
    app.checkbox(key="quote_package_confirmed").check()
    next(button for button in app.button if button.label == "Save quote").click().run()
    assert not app.exception and not app.error
    saved = app.session_state["carrier_quotes"][0]
    assert str(saved.total) == "13.00"
    assert saved.guarantee_status == GUARANTEES[2]
    assert saved.provenance.verification == "Unverified"
    assert "Private Street" not in repr(app.session_state)

    next(button for button in app.button if button.label == "Edit selected quote").click().run()
    app.selectbox(key="quote_discounts").set_value("Unknown")
    next(button for button in app.button if button.label == "Save quote").click().run()
    assert len(app.session_state["carrier_quotes"]) == 1
    assert "discount eligibility" in app.dataframe[0].value["Unranked reason"].iloc[0]

    app.text_area(key="quote_paste").set_value(
        COPY.replace("2026-12-01", today).replace("USPS", "UPS").replace("Ground Advantage", "Ground")
    )
    next(button for button in app.button if button.label == "Extract quote details").click().run()
    assert not app.exception and not app.error
    assert app.selectbox(key="quote_carrier").value == "UPS"
    assert app.text_input(key="quote_service").value == "Ground"
    assert app.text_input(key="quote_total").value == "12.50"
    assert app.checkbox(key="quote_complete").value
    assert not app.checkbox(key="quote_package_confirmed").value
    app.selectbox(key="quote_carrier").set_value("FedEx").run()
    assert app.text_input(key="quote_service").value == ""
    assert app.text_input(key="quote_total").value == ""
    assert not app.checkbox(key="quote_complete").value
    assert len(app.session_state["carrier_quotes"]) == 1


def test_paste_without_carrier_keeps_extracted_fields_when_first_carrier_is_selected():
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py").run()
    app.button[0].click().run()
    app.switch_page("app_pages/ml_predictions.py").run()
    app.radio(key="delivery_section").set_value("Carrier quotes").run()
    app.text_area(key="quote_paste").set_value("Total: $18.50\nTransit: 2–4 calendar days")
    next(button for button in app.button if button.label == "Extract quote details").click().run()
    assert app.selectbox(key="quote_carrier").value is None
    app.selectbox(key="quote_carrier").set_value("FedEx").run()
    assert not app.exception and not app.error
    assert app.text_input(key="quote_total").value == "18.50"
    assert app.selectbox(key="quote_estimate_type").value == ESTIMATE_TYPES[2]
    assert app.number_input(key="quote_lower").value == 2
    assert app.number_input(key="quote_upper").value == 4
    assert not app.checkbox(key="quote_package_confirmed").value
