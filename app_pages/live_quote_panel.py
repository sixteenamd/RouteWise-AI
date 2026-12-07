"""Render owner-enabled quotes only in response to an explicit lookup."""

import os
from collections.abc import Mapping

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from src.carrier_adapter import QuoteRequest
from src.carrier_providers.usps_live import ACTIVATION_FLAGS, USPSLive, enabled
from src.carrier_quotes import ESTIMATE_TYPES
from src.live_quotes import collect_quotes
from src.validation import DELIVERY_SPEEDS, SHIPPING_PREFERENCE_DEFAULTS


def setting(name):
    if name in os.environ:
        return os.environ[name]
    try:
        settings = st.secrets.get("routewise", {})
        return settings.get(name, "") if isinstance(settings, Mapping) else ""
    except StreamlitSecretNotFoundError:
        return ""


def render_live_quotes(shipment):
    settings = {key: setting(key) for key in ACTIVATION_FLAGS}
    if not enabled(settings):
        st.info("Live carrier quotes aren’t available. Enter quotes from the carrier calculators below.")
        return ()
    defaults = SHIPPING_PREFERENCE_DEFAULTS | shipment
    st.subheader("Check USPS retail rates")
    st.caption("USPS lookup covers standard parcels you plan to drop off. UPS and FedEx are available through manual quote entry.")
    with st.form("usps_live_lookup"):
        standard = st.checkbox("This is a standard rectangular parcel with no add-ons or special handling.")
        submitted = st.form_submit_button("Request USPS rates")
    if not submitted:
        return ()
    request = QuoteRequest(
        origin_zip=shipment["origin_zip"], destination_zip=shipment["destination_zip"],
        weight_lb=shipment["weight"], dimensions_in=tuple(shipment[field] for field in ("length", "width", "height")),
        shipping_date=shipment["shipping_date"], shipping_mode=shipment["mode"],
        tender=defaults["tender"], destination_type=defaults["destination_type"],
        pricing_tier="Retail", standard_parcel=standard,
    )
    for key in (
        "ROUTEWISE_USPS_REQUESTS_PER_HOUR", "ROUTEWISE_USPS_CLIENT_ID",
        "ROUTEWISE_USPS_CLIENT_SECRET", "ROUTEWISE_USPS_STANDARDS_ENABLED",
    ):
        settings[key] = setting(key)
    result = collect_quotes({"USPS": USPSLive(settings)}, request)["USPS"]
    if result.unavailable_reason:
        st.info(result.unavailable_reason)
    for message in result.warnings:
        st.info(message)
    if result.reference_notes:
        st.caption("USPS service-standard directory · published reference only, without a shipment ETA or guarantee")
        for note in result.reference_notes:
            st.write(note)
    return result.offers


def speed_fit(quote, shipment):
    speed = shipment.get("speed", DELIVERY_SPEEDS[0])
    if speed == DELIVERY_SPEEDS[0]:
        return "Any speed"
    if quote.estimate_type not in ESTIMATE_TYPES[1:3]:
        return "No comparable calendar-day estimate"
    limit = 2 if speed == DELIVERY_SPEEDS[1] else 5
    return "Within preference" if quote.transit[0] <= limit else "Outside preference"
