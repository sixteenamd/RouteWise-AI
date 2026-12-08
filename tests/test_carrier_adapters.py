from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from src.carrier_adapter import CarrierConfig, QuoteRequest
from src.carrier_providers.common import FixtureContext, FixtureResponse, MOCK_PROVENANCE
from src.carrier_providers.fedex import RATES, FedExAdapter
from src.carrier_providers.ups import RATING, TIME_IN_TRANSIT, UPSAdapter
from src.carrier_providers.usps import DOMESTIC_PRICES, SERVICE_STANDARDS, SHIPPING_OPTIONS, USPSAdapter
from src.carrier_quotes import ESTIMATE_TYPES, GUARANTEES, compare_quotes

BASE = Path(__file__).resolve().parent
NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
SHIP = date(2026, 12, 1)
REQUEST = QuoteRequest("66083", "80202", 8.0, (14.0, 10.0, 8.0), SHIP,
                       "Personal", "Drop-off", "Residential", "Unknown")
SHIPMENT = {"origin_zip": "66083", "destination_zip": "80202", "weight": 8,
            "length": 14, "width": 10, "height": 8, "mode": "Personal", "shipping_date": SHIP}
ENABLED = CarrierConfig(usps=True, ups=True, fedex=True)
CONDITIONS = {"tender": "Drop-off", "destination_type": "Residential", "discounts": "None",
              "surcharges": "None", "cutoff": "Tender before applicable cutoff"}
BASE_CONTEXT = FixtureContext(shipment_match=True, complete_price=True, conditions=CONDITIONS, service_terms_key="synthetic-standard-parcel")
FIXTURE_CONTEXT = {
    ("USPS_GROUND_ADVANTAGE", "Retail"): BASE_CONTEXT,
    ("03", "Retail"): BASE_CONTEXT,
    ("03", "Account"): replace(BASE_CONTEXT, pricing_eligible=True, conditions=CONDITIONS | {
        "discounts": "Included and eligible", "surcharges": "Included",
    }),
    ("FEDEX_2_DAY", "Retail"): replace(
        BASE_CONTEXT, conditions=CONDITIONS | {"surcharges": "Included"},
        terms_reference="Synthetic terms reference", guarantee_applicable=True,
        guarantee_conditions=("Synthetic cutoff condition",), expires_at=NOW + timedelta(hours=2),
    ),
}


def fixtures(carrier):
    path = BASE / "fixtures" / "carrier_adapters" / f"{carrier}.json"
    return {key: FixtureResponse(200, value, NOW, FIXTURE_CONTEXT)
            for key, value in json.loads(path.read_text()).items()}


def transport(replies):
    def send(operation, request):
        assert request == REQUEST
        reply = replies[operation]
        if isinstance(reply, Exception):
            raise reply
        return reply
    return Mock(side_effect=send)


@pytest.mark.parametrize("adapter", [USPSAdapter, UPSAdapter, FedExAdapter])
def test_disabled_adapter_does_not_invoke_even_an_injected_transport(adapter):
    fake = Mock(side_effect=AssertionError("Transport must remain unused"))
    result = adapter(transport=fake).quotes(REQUEST)
    assert not result.offers and "disabled" in result.unavailable_reason
    fake.assert_not_called()
    assert "Live access is unsupported" in adapter(ENABLED).quotes(REQUEST).unavailable_reason


@pytest.mark.parametrize(("preference", "top"), [
    ("Cheapest", "UPS"), ("Fastest", "FedEx"), ("Balanced", "USPS"),
])
def test_mock_offers_compare_without_manual_groups(preference, top):
    offers = []
    for carrier, adapter in (("usps", USPSAdapter), ("ups", UPSAdapter), ("fedex", FedExAdapter)):
        fake = transport(fixtures(carrier))
        response = adapter(ENABLED, fake).quotes(REQUEST)
        assert not response.warnings
        assert fake.call_count == len(fixtures(carrier))
        offers.extend(response.offers)
    rows = compare_quotes(offers, SHIPMENT | {"priority": preference}, now=NOW)
    assert len(rows) == 4 and len({row.group for row in rows}) == 1
    assert [row.rank for row in rows] == ([1, 2, 3, 3] if preference == "Fastest" else [1, 2, 3, 4])
    assert rows[0].quote.carrier == top
    negotiated = next(offer for offer in offers if offer.pricing_tier == "Account")
    assert negotiated.included_fees == (("Fuel", Decimal("1.00")),)
    assert negotiated.pricing_eligibility_confirmed
    assert {offer.provenance.channel for offer in offers} == {MOCK_PROVENANCE}
    assert {offer.provenance.verification for offer in offers} == {"Simulated"}
    assert all(offer.provenance.retrieved_at == NOW for offer in offers)
    guaranteed = compare_quotes(offers, SHIPMENT | {"priority": preference},
                                now=NOW, guaranteed_only=True)
    assert all(row.reason == "Applicable guarantee not verified" for row in guaranteed)


def test_usps_price_fallback_and_service_standard_keep_partial_results():
    records = fixtures("usps")
    records[SHIPPING_OPTIONS] = replace(records[SHIPPING_OPTIONS], status=429, body={"secret": "discard"})
    result = USPSAdapter(ENABLED, transport(records)).quotes(REQUEST)
    assert "HTTP 429" in result.warnings[0]
    assert "discard" not in str(result)
    offer, = result.offers
    assert offer.total == Decimal("11.00") and offer.complete_total
    assert offer.source == DOMESTIC_PRICES
    assert offer.delivery_date == date(2026, 12, 4)

    records[DOMESTIC_PRICES] = replace(records[DOMESTIC_PRICES], status=401)
    partial = USPSAdapter(ENABLED, transport(records)).quotes(REQUEST)
    offer, = partial.offers
    assert offer.total is None and offer.delivery_date == date(2026, 12, 4)
    assert any("authorization failed" in warning for warning in partial.warnings)


def test_ups_timeout_preserves_prices_and_conflicts_remove_delivery_estimate():
    records = fixtures("ups")
    records[TIME_IN_TRANSIT] = TimeoutError("secret details")
    partial = UPSAdapter(ENABLED, transport(records)).quotes(REQUEST)
    assert "timed out" in " ".join(partial.warnings)
    assert "secret" not in str(partial)
    assert {offer.total for offer in partial.offers} == {Decimal("10.00"), Decimal("14.00")}
    assert all(offer.estimate_type == ESTIMATE_TYPES[0] for offer in partial.offers)

    records = fixtures("ups")
    rows = records[TIME_IN_TRANSIT].body["emsResponse"]["services"]
    rows.append(rows[0] | {"deliveryDate": "2026-12-07", "guaranteeIndicator": "1"})
    conflict = UPSAdapter(ENABLED, transport(records)).quotes(REQUEST)
    assert len(conflict.offers) == 2
    assert all(offer.estimate_type == ESTIMATE_TYPES[0] for offer in conflict.offers)
    assert all(offer.guarantee_status == GUARANTEES[0] for offer in conflict.offers)
    assert any("conflicting delivery" in warning for warning in conflict.warnings)


def test_fedex_preserves_valid_record_when_other_rows_or_delivery_are_invalid():
    records = fixtures("fedex")
    rows = records[RATES].body["output"]["rateReplyDetails"]
    rows.extend([{"changedField": "unexpected"}, rows[0] | {
        "serviceType": "FEDEX_GROUND", "commit": {"date": "bad date"},
    }])
    response = FedExAdapter(ENABLED, transport(records)).quotes(REQUEST)
    assert len(response.offers) == 2
    assert any("records were not usable" in warning for warning in response.warnings)
    assert any("invalid delivery" in warning for warning in response.warnings)
    assert response.offers[1].total == Decimal("15.00")
    assert response.offers[1].estimate_type == ESTIMATE_TYPES[0]


@pytest.mark.parametrize("change", [
    {"suspended": True},
    {"exclusions": ("Holiday suspension applies",)},
])
def test_fedex_applicable_exclusions_prevent_guarantee(change):
    records = fixtures("fedex")
    key = ("FEDEX_2_DAY", "Retail")
    records[RATES] = replace(records[RATES], context={key: replace(FIXTURE_CONTEXT[key], **change)})
    offer, = FedExAdapter(ENABLED, transport(records)).quotes(REQUEST).offers
    assert offer.guarantee_status == GUARANTEES[1]
    assert not offer.guarantee_evidence.applicability_checked
    assert offer.guarantee_evidence.exclusions == change.get("exclusions", ())


def test_expired_quote_and_incompatible_tender_are_excluded():
    fedex = FedExAdapter(ENABLED, transport(fixtures("fedex"))).quotes(REQUEST).offers[0]
    records = fixtures("ups")
    records[RATING] = replace(records[RATING], context={
        ("03", "Retail"): replace(BASE_CONTEXT, conditions=CONDITIONS | {"tender": "Pickup"}),
        ("03", "Account"): replace(FIXTURE_CONTEXT[("03", "Account")], pricing_eligible=False),
    })
    ups = UPSAdapter(ENABLED, transport(records)).quotes(REQUEST).offers
    rows = compare_quotes([fedex, *ups], SHIPMENT | {"priority": "Cheapest"},
                          now=NOW + timedelta(hours=3))
    assert {row.reason for row in rows} == {
        "Quote has expired", "Shipment and package match not confirmed",
        "Confirm eligibility for this account or commercial rate",
    }


def test_unrecognized_top_level_schema_fails_closed():
    records = fixtures("fedex")
    records[RATES] = replace(records[RATES], body={"different": "schema"})
    result = FedExAdapter(ENABLED, transport(records)).quotes(REQUEST)
    assert not result.offers and result.unavailable_reason
    assert "unsupported response schema" in result.warnings[0]


def test_all_pages_work_without_network_or_synthetic_offers(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    app = AppTest.from_file(BASE.parent / "app.py").run()
    assert app.title[0].value == "Shipment Planner"
    app.button[0].click().run()
    assert not app.exception
    app.switch_page("app_pages/ml_predictions.py").run()
    app.radio(key="delivery_section").set_value("Carrier quotes").run()
    assert not app.dataframe
    assert "No quotes saved" in " ".join(item.value for item in app.markdown)
    for page, title in (
        ("ml_predictions", "Delivery Dashboard"),
        ("recommendations", "Ask RouteWise"), ("business_analytics", "My Shipments"),
        ("shipment_input", "Shipment Planner"),
    ):
        app.switch_page(f"app_pages/{page}.py").run()
        assert not app.exception
        assert app.title[0].value == title


def test_mismatched_supplement_cannot_enrich_otherwise_usable_rate():
    records = fixtures("ups")
    records[TIME_IN_TRANSIT] = replace(records[TIME_IN_TRANSIT], context={
        ("03", "Retail"): replace(BASE_CONTEXT, conditions=CONDITIONS | {"tender": "Pickup"}),
        ("03", "Account"): FIXTURE_CONTEXT[("03", "Account")],
    })
    response = UPSAdapter(ENABLED, transport(records)).quotes(REQUEST)
    retail, account = response.offers
    assert retail.complete_total and retail.estimate_type == ESTIMATE_TYPES[0]
    assert account.delivery_date == date(2026, 12, 6)
    assert any("supplemental shipment assumptions" in warning for warning in response.warnings)


@pytest.mark.parametrize("invalid_primary", [
    {"fees": None},
    {"fees": [{"type": "Fuel", "amount": "invalid"}]},
    {"currency": "CAD"},
    {"currency": None},
    {"totalPrice": None},
])
def test_usps_complete_matching_fallback_replaces_unusable_primary(invalid_primary):
    records = fixtures("usps")
    records[SHIPPING_OPTIONS].body["shippingOptions"][0].update(invalid_primary)
    records[DOMESTIC_PRICES].body["rates"][0]["totalPrice"] = "12.25"
    result = USPSAdapter(ENABLED, transport(records)).quotes(REQUEST)
    offer, = result.offers
    assert offer.total == Decimal("12.25") and offer.complete_total
    assert offer.provenance.reference == DOMESTIC_PRICES
    assert offer.delivery_date == date(2026, 12, 4)
    assert any("used complete matching fallback" in warning for warning in result.warnings)


def test_usps_fallback_when_primary_fee_completeness_is_unconfirmed():
    records = fixtures("usps")
    key = ("USPS_GROUND_ADVANTAGE", "Retail")
    records[SHIPPING_OPTIONS] = replace(records[SHIPPING_OPTIONS], context={
        key: replace(BASE_CONTEXT, complete_price=False),
    })
    offer, = USPSAdapter(ENABLED, transport(records)).quotes(REQUEST).offers
    assert offer.source == DOMESTIC_PRICES and offer.complete_total


@pytest.mark.parametrize("change", [
    {"service_terms_key": None},
    {"service_terms_key": "flat-rate-box"},
    {"conditions": CONDITIONS | {"tender": "Pickup"}},
    {"complete_price": False},
    {"expires_at": NOW},
])
def test_usps_does_not_substitute_incompatible_or_incomplete_fallback(change):
    records = fixtures("usps")
    records[SHIPPING_OPTIONS].body["shippingOptions"][0]["fees"] = None
    key = ("USPS_GROUND_ADVANTAGE", "Retail")
    records[DOMESTIC_PRICES] = replace(records[DOMESTIC_PRICES], context={
        key: replace(BASE_CONTEXT, **change),
    })
    result = USPSAdapter(ENABLED, transport(records)).quotes(REQUEST)
    offer, = result.offers
    assert offer.source == SHIPPING_OPTIONS and not offer.complete_total
    assert any("no unique complete fallback" in warning for warning in result.warnings)


def test_usps_does_not_pick_arbitrarily_between_conflicting_fallback_totals():
    records = fixtures("usps")
    records[SHIPPING_OPTIONS].body["shippingOptions"][0]["fees"] = None
    rates = records[DOMESTIC_PRICES].body["rates"]
    rates.append(rates[0] | {"totalPrice": "19.00"})
    result = USPSAdapter(ENABLED, transport(records)).quotes(REQUEST)
    offer, = result.offers
    assert offer.source == SHIPPING_OPTIONS and not offer.complete_total
    assert any("no unique complete fallback" in warning for warning in result.warnings)


def test_usps_complete_primary_is_kept_and_other_tier_stays_separate():
    records = fixtures("usps")
    rates = records[DOMESTIC_PRICES].body["rates"]
    rates[0]["totalPrice"] = "9.00"
    rates.append(rates[0] | {"priceType": "COMMERCIAL", "totalPrice": "8.00"})
    result = USPSAdapter(ENABLED, transport(records)).quotes(REQUEST)
    primary, separate = result.offers
    assert primary.source == SHIPPING_OPTIONS and primary.total == Decimal("11.00")
    assert separate.source == DOMESTIC_PRICES and separate.pricing_tier == "Commercial published"
    assert not separate.pricing_eligibility_confirmed
    assert not any("used complete matching fallback" in warning for warning in result.warnings)
