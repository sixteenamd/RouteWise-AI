from dataclasses import replace
from datetime import date
from email.message import Message
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from streamlit.testing.v1 import AppTest

from src.carrier_adapter import QuoteRequest
from src.carrier_providers import usps_live as usps
from src.carrier_quotes import ESTIMATE_TYPES, compare_quotes
from src.live_quotes import collect_quotes

SETTINGS = {
    "ROUTEWISE_LIVE_QUOTES": "true",
    "ROUTEWISE_USPS_ENABLED": "true",
    "ROUTEWISE_USPS_AUTHORIZED_FREE_USE": "true",
    "ROUTEWISE_USPS_REQUESTS_PER_HOUR": "4",
    "ROUTEWISE_USPS_CLIENT_ID": "fixture-key",
    "ROUTEWISE_USPS_CLIENT_SECRET": "fixture-secret",
}
REQUEST = QuoteRequest("02101", "66083", 2, (12, 10, 6), date.today(), "Personal",
                       "Drop-off", "Residential", "Retail", standard_parcel=True)
APP = Path(__file__).resolve().parents[1] / "app.py"


def rate(**updates):
    return {"priceType": "RETAIL", "mailClass": "USPS_GROUND_ADVANTAGE", "price": 8,
            "startDate": REQUEST.shipping_date.isoformat(), "endDate": "",
            "fees": [{"name": "Example fee", "price": 2}], **updates}


def transport_for(*options):
    return Mock(side_effect=[{"access_token": "fixture-token"},
                             {"rateOptions": list(options)}])


@pytest.mark.parametrize("missing", SETTINGS)
def test_gates_require_owner_authorization_and_credentials(missing):
    settings = {key: value for key, value in SETTINGS.items() if key != missing}
    transport = Mock()
    result = usps.USPSLive(settings, transport=transport, budget=usps.RequestBudget()).quotes(REQUEST)
    assert not result.offers and result.unavailable_reason
    transport.assert_not_called()


@pytest.mark.parametrize("changes", [{"standard_parcel": False}, {"tender": "Pickup"}, {"weight_lb": 71}])
def test_unsupported_shipments_do_not_request_tokens(changes):
    transport = Mock()
    result = usps.USPSLive(SETTINGS, transport=transport, budget=usps.RequestBudget()).quotes(
        replace(REQUEST, **changes)
    )
    assert not result.offers and result.unavailable_reason
    transport.assert_not_called()


def test_token_payload_bearer_and_nested_price_use_existing_ranking():
    transport = transport_for(
        {"totalBasePrice": 10, "rates": [rate()]},
        {"totalBasePrice": 11, "rates": [rate(mailClass="PRIORITY_MAIL", price=9)]},
    )
    result = usps.USPSLive(SETTINGS, transport=transport, budget=usps.RequestBudget()).quotes(REQUEST)
    assert len(result.offers) == 2
    offer = result.offers[0]
    assert offer.complete_total and offer.total == 10 and offer.pricing_tier == "Retail"
    assert offer.terms == "Included fees: USD 2.00"
    assert offer.delivery_date is None and offer.estimate_type == ESTIMATE_TYPES[0]
    assert offer.provenance.reference.endswith(usps.PRICES)
    assert offer.provenance.expires_at > offer.provenance.retrieved_at
    assert transport.call_args_list[0].args == (
        usps.TOKEN, {"grant_type": "client_credentials", "client_id": "fixture-key",
                     "client_secret": "fixture-secret"}, None,
    )
    path, payload, token = transport.call_args_list[1].args
    assert path == usps.PRICES and token == "fixture-token"
    assert payload["originZIPCode"] == "02101" and payload["extraServices"] == []
    assert payload["priceType"] == "RETAIL" and payload["mailingDate"] == REQUEST.shipping_date.isoformat()
    shipment = dict(zip(("origin_zip", "destination_zip", "weight", "length", "width", "height",
                         "shipping_date", "mode"), offer.identity))
    assert [row.rank for row in compare_quotes(result.offers, shipment | {"priority": "Cheapest"})] == [1, 2]
    assert all(row.rank is None for row in compare_quotes(result.offers, shipment | {"priority": "Fastest"}))


@pytest.mark.parametrize("bad", [
    {"fees": []}, {"startDate": "2000-01-01", "endDate": "2001-01-01"},
    {"warnings": [{"message": "redacted"}]}, {"currency": "CAD"},
])
def test_partial_response_stays_visible_and_unranked(bad):
    result = usps.USPSLive(SETTINGS, transport=transport_for({"totalBasePrice": 10, "rates": [rate(**bad)]}),
                           budget=usps.RequestBudget()).quotes(REQUEST)
    assert len(result.offers) == 1
    assert not result.offers[0].complete_total


def test_service_standard_is_only_reference_and_failure_preserves_rates():
    transport = Mock(side_effect=[
        {"access_token": "fixture-token"}, {"rateOptions": [{"totalBasePrice": 10, "rates": [rate()]}]},
        {"effectiveDate": "2020-01-01", "standards": [
            {"originZIPCode": "02101", "destinationZIPCode": "66083", "GAHSvcStd": 3}
        ]},
        usps.ProviderError("Reference unavailable."),
    ])
    result = usps.USPSLive(SETTINGS | {"ROUTEWISE_USPS_STANDARDS_ENABLED": "true"},
                           transport=transport, budget=usps.RequestBudget()).quotes(REQUEST)
    assert result.offers[0].delivery_date is None
    assert result.reference_notes == ("Ground Advantage: 3 days in the USPS directory effective 2020-01-01.",)
    assert result.warnings


def test_http_errors_are_sanitized_and_rate_limit_cools_off():
    opener = Mock()
    for code, expected in ((403, "authorization"), (429, "rate limited"), (500, "did not return")):
        headers = Message()
        headers["Retry-After"] = "120"
        opener.open.side_effect = HTTPError("https://example.invalid/private", code, "secret", headers, None)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(usps, "build_opener", Mock(return_value=opener))
            with pytest.raises(usps.ProviderError, match=expected):
                usps.post(usps.TOKEN, {})
    transport = Mock(side_effect=usps.Throttled("120"))
    provider = usps.USPSLive(SETTINGS, transport=transport, budget=usps.RequestBudget())
    assert "rate limited" in provider.quotes(REQUEST).unavailable_reason
    assert "request limit" in provider.quotes(REQUEST).unavailable_reason
    assert transport.call_count == 1


def test_unavailable_provider_does_not_block_successful_provider():
    broken = Mock()
    broken.quotes.side_effect = TimeoutError("private details")
    response = collect_quotes({
        "Unreachable": broken,
        "USPS": usps.USPSLive(SETTINGS, transport=transport_for({"totalBasePrice": 10, "rates": [rate()]}),
                              budget=usps.RequestBudget()),
    }, REQUEST)
    assert "private details" not in response["Unreachable"].unavailable_reason
    assert response["USPS"].offers


def test_default_ui_keeps_manual_form_and_never_creates_live_provider(monkeypatch):
    for key in SETTINGS:
        monkeypatch.delenv(key, raising=False)
    provider = Mock(side_effect=AssertionError("The disabled UI must not start a live provider."))
    monkeypatch.setattr("app_pages.live_quote_panel.USPSLive", provider)
    app = AppTest.from_file(APP).run()
    app.button[0].click().run()
    assert not app.exception
    assert "Live carrier quotes" in app.info[0].value
    assert any(button.label == "Save quote" for button in app.button)
    provider.assert_not_called()


def test_malformed_token_never_reaches_rating():
    transport = Mock(return_value={"access_token": "fixture\ninvalid"})
    result = usps.USPSLive(SETTINGS, transport=transport, budget=usps.RequestBudget()).quotes(REQUEST)
    assert "usable access token" in result.unavailable_reason
    assert transport.call_count == 1


def test_enabled_ui_requires_explicit_lookup_and_combines_comparable_rates(monkeypatch):
    for key, value in SETTINGS.items():
        monkeypatch.setenv(key, value)
    transport = transport_for(
        {"totalBasePrice": 10, "rates": [rate()]},
        {"totalBasePrice": 11, "rates": [rate(mailClass="PRIORITY_MAIL", price=9)]},
    )
    monkeypatch.setattr(
        "app_pages.live_quote_panel.USPSLive",
        lambda settings: usps.USPSLive(settings, transport=transport, budget=usps.RequestBudget()),
    )
    app = AppTest.from_file(APP).run()
    app.selectbox[0].set_value("Cheapest")
    app.button[0].click().run()
    app.switch_page("app_pages/carrier_rates.py").run()
    transport.assert_not_called()
    next(checkbox for checkbox in app.checkbox if "standard rectangular parcel" in checkbox.label).check()
    next(button for button in app.button if button.label == "Request USPS rates").click().run()
    assert not app.exception
    assert transport.call_count == 2
    assert app.dataframe[0].value["Rank"].tolist() == ["1", "2"]
    assert app.dataframe[0].value["Data source"].tolist() == ["USPS Domestic Prices API"] * 2
    assert app.dataframe[0].value["Delivery estimate"].tolist() == ["Not provided"] * 2
    assert any("Ground Advantage" in item.value for item in app.text)
    assert app.session_state.get("carrier_quotes", []) == []
    app.run()
    assert transport.call_count == 2 and not app.dataframe


def test_settings_can_use_streamlit_secrets_with_environment_precedence(monkeypatch):
    from app_pages import live_quote_panel

    key = "ROUTEWISE_USPS_ENABLED"
    monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(live_quote_panel.st, "secrets", {"routewise": {key: "true"}})
    assert live_quote_panel.setting(key) == "true"
    monkeypatch.setenv(key, "false")
    assert live_quote_panel.setting(key) == "false"
