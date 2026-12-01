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
SHIPMENT = {"priority": "Cheapest", "shipping_date": SHIP, "origin_zip": "66083",
            "destination_zip": "80202", "weight": 8, "length": 14, "width": 10,
            "height": 8, "mode": "Personal"}


def compare(quotes, priority):
    return compare_quotes(quotes, SHIPMENT | {"priority": priority})
APP = Path(__file__).resolve().parents[1] / "app.py"


def quote(**changes):
    values = {
        "carrier": "USPS", "service": "Example service", "total_text": "12.50",
        "complete_total": True, "shipping_date": SHIP, "obtained": TODAY,
        "guarantee": GUARANTEES[0], "shipment": SHIPMENT, "package_confirmed": True,
        "pricing_tier": "Retail", "tender": "Drop-off", "destination_type": "Residential",
        "discounts": "None", "surcharges": "Included", "cutoff": "Source states no cutoff",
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
    ({"pricing_tier": "Free sample"}, "supported quote conditions"),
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
    rows = compare([a, b, c, incomplete, missing], "Cheapest")
    assert [row.rank for row in rows] == [1, 1, 3, None, None]
    assert rows[0].quote == b
    assert rows[1].quote == c
    assert all("Complete USD" in row.reason for row in rows[-2:])


def test_fastest_separates_units_dates_guarantees_and_terms():
    slower = quote(lower=1, upper=4)
    faster = quote(carrier="UPS", lower=2, upper=3)
    unmatched = [
        quote(estimate_type=ESTIMATE_TYPES[3]),
        quote(estimate_type=ESTIMATE_TYPES[1], delivery_date=SHIP),
        quote(pricing_tier="Account", guarantee=GUARANTEES[2], qualifications="Published terms apply"),
        quote(tender="Pickup"),
        quote(shipping_date=SHIP + timedelta(days=1)),
        quote(estimate_type=ESTIMATE_TYPES[0]),
        quote(discounts="Unknown"),
    ]
    rows = compare([slower, faster, *unmatched], "Fastest")
    assert [row.quote for row in rows[:2]] == [faster, slower]
    assert [row.rank for row in rows[:2]] == [1, 2]
    assert all(row.rank is None and row.reason for row in rows[2:])


def test_balanced_uses_documented_weights_and_zero_spread():
    low_price = quote(total_text="10")
    low_time = quote(carrier="UPS", total_text="20", lower=1, upper=2)
    results = compare([low_price, low_time], "Balanced")
    assert [(row.quote, row.score) for row in results] == [
        (low_price, Decimal("0.40")), (low_time, Decimal("0.60")),
    ]
    tied = compare([low_price, replace(low_price, carrier="FedEx")], "Balanced")
    assert [(row.rank, row.score) for row in tied] == [(1, 0), (1, 0)]
    assert compare([], "Balanced") == []


def test_offline_answers_only_from_supported_context():
    shipment = SHIPMENT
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
        app.selectbox(key="quote_carrier").set_value(carrier).run()
        app.text_input(key="quote_service").set_value("Test service")
        app.text_input(key="quote_total").set_value(amount)
        for key, value in {
            "pricing_tier": "Account" if carrier == "UPS" else "Retail",
            "tender": "Drop-off", "destination_type": "Residential",
            "discounts": "Included and eligible" if carrier == "UPS" else "None",
            "surcharges": "Included" if carrier == "UPS" else "None",
        }.items():
            app.selectbox(key=f"quote_{key}").set_value(value)
        if carrier == "UPS":
            app.checkbox(key="quote_pricing_eligible").check()
        app.checkbox(key="quote_complete").check()
        app.checkbox(key="quote_package_confirmed").check()
        next(button for button in app.button if button.label == "Save quote").click().run()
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


def test_unknown_surcharges_and_unconfirmed_package_are_not_equivalent():
    rows = compare([
        quote(surcharges="Unknown"), quote(discounts="Unknown"),
        quote(package_confirmed=False), replace(quote(), identity=None),
    ], "Cheapest")
    assert all(row.rank is None for row in rows)
    assert {row.reason for row in rows} == {
        "Confirm surcharges", "Confirm discount eligibility", "Shipment and package match not confirmed",
    }


def test_business_windows_need_same_documented_calendar_and_cutoff():
    a = quote(estimate_type=ESTIMATE_TYPES[3], calendar="Mon–Fri except U.S. federal holidays")
    b = replace(a, carrier="UPS", upper=2)
    alternate = replace(a, calendar="Mon–Sat except U.S. federal holidays")
    missing = replace(a, cutoff="Unknown")
    rows = compare([a, b, alternate, missing], "Fastest")
    assert [row.quote for row in rows[:2]] == [b, a]
    assert all(row.rank is None and row.reason for row in rows[2:])


def test_guaranteed_filter_requires_authenticated_applicable_evidence():
    from src.carrier_quotes import GuaranteeEvidence, Provenance, VERIFIED_GUARANTEE

    claim = quote(guarantee=GUARANTEES[2])
    evidence = GuaranteeEvidence(VERIFIED_GUARANTEE, "terms-reference", applicability_checked=True)
    forged = replace(claim, guarantee_evidence=evidence)
    authenticated = Provenance(channel="Official carrier API", verification="Authenticated")
    verified = replace(claim, provenance=authenticated, guarantee_evidence=evidence)
    verified_peer = replace(verified, carrier="UPS")
    incomplete = replace(verified, guarantee_evidence=replace(evidence, applicability_checked=False))
    rows = compare_quotes([claim, forged, verified, verified_peer, incomplete], SHIPMENT,
                          guaranteed_only=True)
    assert [row.quote for row in rows[:2]] == [verified, verified_peer]
    assert [row.rank for row in rows[:2]] == [1, 1]
    assert all(row.reason == "Applicable guarantee not verified" for row in rows[2:])
    assert forged.guarantee_status == GUARANTEES[2]


def test_balanced_breakdown_and_offline_explanation_match():
    rows = compare([quote(total_text="10"), quote(carrier="UPS", total_text="20", lower=1, upper=2)], "Balanced")
    assert [(row.price_contribution, row.delivery_contribution) for row in rows] == [
        (Decimal("0"), Decimal("0.40")), (Decimal("0.60"), Decimal("0")),
    ]
    _, answer = guide("Compare quotes", None, SHIPMENT | {"priority": "Balanced"}, None,
                      [row.quote for row in rows])
    assert "price contribution 0.000 + delivery contribution 0.400 = 0.400" in answer
    assert "guarantee: Unknown" in answer


def test_known_expiry_and_non_usd_price_are_excluded():
    from datetime import datetime, timezone

    from src.carrier_quotes import Provenance

    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    expired = replace(quote(), provenance=Provenance(expires_at=now))
    foreign = replace(quote(), currency="CAD")
    rows = compare_quotes([expired, foreign], SHIPMENT, now=now)
    assert {row.reason for row in rows} == {
        "Quote has expired", "Complete USD total missing or unconfirmed",
    }


@pytest.mark.parametrize(("priority", "ranked_carriers"), [
    ("Cheapest", ["UPS", "USPS", "FedEx"]),
    ("Fastest", ["FedEx", "USPS", "UPS"]),
    ("Balanced", ["USPS", "UPS", "FedEx"]),
])
def test_eligible_carriers_rank_together_across_pricing_tiers(priority, ranked_carriers):
    usps = quote(total_text="11", surcharges="None", lower=2, upper=3)
    ups = quote(carrier="UPS", total_text="10", pricing_tier="Account",
                pricing_eligibility_confirmed=True, discounts="Included and eligible",
                surcharges="Included", lower=3, upper=5)
    fedex = quote(carrier="FedEx", total_text="15", pricing_tier="Commercial published",
                  pricing_eligibility_confirmed=True, surcharges="Included", lower=1, upper=1)

    rows = compare([usps, ups, fedex], priority)

    assert [row.quote.carrier for row in rows] == ranked_carriers
    assert [row.rank for row in rows] == [1, 2, 3]
    assert len({row.group for row in rows}) == 1


@pytest.mark.parametrize("priority", ["Cheapest", "Fastest", "Balanced"])
def test_same_eligibility_exclusions_apply_to_every_preference(priority):
    rows = compare([
        quote(pricing_tier="Account"), quote(pricing_tier="Commercial published"),
        quote(complete_total=False), quote(surcharges="Omitted"),
        quote(discounts="Unknown"),
    ], priority)

    assert all(row.rank is None for row in rows)
    assert {row.reason for row in rows} == {
        "Confirm eligibility for this account or commercial rate",
        "Complete USD total missing or unconfirmed",
        "Applicable surcharges omitted",
        "Confirm discount eligibility",
    }
