from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.carrier_quotes import ESTIMATE_TYPES, GUARANTEES, compare_quotes, create_quote
from src.offline_shipping_guidance import guide

TODAY = date(2026, 12, 1)
SHIP = TODAY + timedelta(days=1)
APP = Path(__file__).resolve().parents[1] / "app.py"


def quote(**changes):
    values = {
        "carrier": "USPS", "service": "Example service", "total_text": "12.50",
        "complete_total": True, "shipping_date": SHIP, "obtained": TODAY,
        "guarantee": GUARANTEES[0], "terms": "Same drop-off terms",
        "qualifications": "", "estimate_type": ESTIMATE_TYPES[2],
        "lower": 2, "upper": 4, "today": TODAY,
    }
    return create_quote(**(values | changes))


@pytest.mark.parametrize("changes, expected", [
    ({"total_text": "NaN"}, "USD amount"),
    ({"total_text": "-2"}, "USD amount"),
    ({"total_text": "1.001"}, "USD amount"),
    ({"service": " "}, "service name"),
    ({"obtained": SHIP}, "quote date"),
    ({"shipping_date": TODAY - timedelta(days=1)}, "quote date"),
    ({"lower": 5}, "window endpoints"),
    ({"upper": None}, "window endpoints"),
    ({"estimate_type": ESTIMATE_TYPES[1], "delivery_date": TODAY}, "estimated delivery date"),
    ({"guarantee": GUARANTEES[2]}, "guarantee qualifications"),
])
def test_quote_validation(changes, expected):
    with pytest.raises(ValueError, match=expected):
        quote(**changes)


def test_cheapest_uses_complete_totals_and_marks_ties():
    a = quote()
    b = quote(carrier="UPS", total_text="9.50", estimate_type=ESTIMATE_TYPES[0])
    c = quote(carrier="FedEx", total_text="9.50")
    incomplete = quote(total_text="1", complete_total=False)
    missing = quote(total_text="")
    rows = compare_quotes([a, b, c, incomplete, missing], "Cheapest", SHIP)
    assert [row.rank for row in rows] == [1, 1, 3, None, None]
    assert rows[0].quote == b
    assert rows[1].quote == c
    assert all("Complete USD" in row.reason for row in rows[-2:])


def test_fastest_separates_units_dates_guarantees_and_terms():
    slower = quote(lower=1, upper=4)
    faster = quote(carrier="UPS", lower=2, upper=3, total_text="")
    unmatched = [
        quote(estimate_type=ESTIMATE_TYPES[3]),
        quote(estimate_type=ESTIMATE_TYPES[1], delivery_date=SHIP),
        quote(guarantee=GUARANTEES[2], qualifications="Published terms apply"),
        quote(terms="Pickup surcharge"),
        quote(shipping_date=SHIP + timedelta(days=1)),
        quote(estimate_type=ESTIMATE_TYPES[0]),
        quote(terms=""),
    ]
    rows = compare_quotes([slower, faster, *unmatched], "Fastest", SHIP)
    assert [row.quote for row in rows[:2]] == [faster, slower]
    assert [row.rank for row in rows[:2]] == [1, 2]
    assert all(row.rank is None and row.reason for row in rows[2:])


def test_balanced_uses_documented_weights_and_zero_spread():
    low_price = quote(total_text="10")
    low_time = quote(carrier="UPS", total_text="20", lower=1, upper=2)
    results = compare_quotes([low_price, low_time], "Balanced", SHIP)
    assert [(row.quote, row.score) for row in results] == [
        (low_price, Decimal("0.40")), (low_time, Decimal("0.60")),
    ]
    tied = compare_quotes([low_price, replace(low_price, carrier="FedEx")], "Balanced", SHIP)
    assert [(row.rank, row.score) for row in tied] == [(1, 0), (1, 0)]
    assert compare_quotes([], "Balanced", SHIP) == []


def test_offline_answers_only_from_supported_context():
    shipment = {"shipping_date": SHIP, "priority": "Cheapest"}
    historical = {"days": 9.41}
    _, unavailable = guide("What are the rates?", None, shipment, historical)
    assert "No user-entered quotes" in unavailable
    assert "9.41" not in unavailable

    saved = [quote(), quote(carrier="UPS", total_text="8.75")]
    topic, answer = guide("Compare my quotes", None, shipment, historical, saved)
    assert "user-entered" in answer and "USD 8.75" in answer
    assert "delivery estimate: 2–4 calendar days" in answer
    _, follow_up = guide("Why?", topic, shipment, historical, saved)
    assert follow_up == answer
    _, research = guide("Explain the Olist model", None, shipment, historical, saved)
    assert "9.41 days" in research and "8.75" not in research


def test_streamlit_saves_quotes_and_reuses_them_in_offline_guidance():
    app = AppTest.from_file(APP).run()
    app.selectbox[0].set_value("Cheapest")
    app.button[0].click().run()
    assert not app.exception
    assert "Origin ZIP: 66083" in app.code[0].value
    assert any("No quotes saved" in item.value for item in app.markdown)
    app.switch_page("app_pages/carrier_rates.py").run()

    for carrier, amount in (("USPS", "12.50"), ("UPS", "8.75")):
        app.selectbox[0].set_value(carrier).run()
        app.text_input[0].set_value("Test service")
        app.text_input[1].set_value(amount)
        app.text_input[2].set_value("Same conditions")
        app.checkbox[0].check()
        app.button[0].click().run()
        assert not app.exception
        assert not app.error
    assert app.dataframe[0].value["Quoted USD"].tolist() == ["$8.75", "$12.50"]
    assert app.dataframe[0].value["Rank"].tolist() == ["1", "2"]

    app.switch_page("app_pages/recommendations.py").run()
    app.chat_input[0].set_value("Compare my quotes").run()
    assert not app.exception
    assert "USD 8.75" in app.session_state["guidance_messages"][-1][1]

    app.switch_page("app_pages/shipment_input.py").run()
    app.selectbox[0].set_value("Balanced")
    app.button[0].click().run()
    assert len(app.session_state["carrier_quotes"]) == 2
    assert app.dataframe[0].value["Rank"].tolist() == ["—", "—"]

    app.switch_page("app_pages/shipment_input.py").run()
    app.text_input[1].set_value("01234")
    app.button[0].click().run()
    assert not app.exception
    assert app.session_state["carrier_quotes"] == []
    assert "Destination ZIP: 01234" in app.code[0].value
