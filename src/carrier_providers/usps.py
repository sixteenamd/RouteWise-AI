"""Synthetic USPS Shipping Options, Domestic Prices and Service Standards."""

from src.carrier_quotes import RESTRICTED_TIERS
from src.carrier_providers.common import (
    FixtureContext, MockCarrierAdapter, Rate, commitment, identifier, member, objects, parse_date,
)

SHIPPING_OPTIONS = "USPS Shipping Options"
DOMESTIC_PRICES = "USPS Domestic Prices"
SERVICE_STANDARDS = "USPS Service Standards"
TIERS = {"RETAIL": "Retail", "COMMERCIAL": "Commercial published", "ACCOUNT": "Account"}


def read_rate(row):
    code = identifier(member(row, "mailClass"))
    return [Rate(
        code, code.replace("_", " ").title(),
        TIERS.get(str(row.get("priceType")), "Unknown"),
        row.get("totalPrice"), row.get("currency"), row.get("fees"),
        read_commitment(row)[0][1],
    )]


def read_commitment(row):
    code = identifier(member(row, "mailClass"))
    return [(code, commitment(
        delivery=row.get("expectedDeliveryDate"), lower=row.get("minDays"),
        upper=row.get("maxDays"), unit=row.get("dayType"), guarantee=row.get("guaranteed"),
    ))]


def usable_price(offer, at):
    return (
        offer.complete_total and offer.total is not None and offer.currency == "USD"
        and offer.package_confirmed and offer.pricing_tier != "Unknown"
        and offer.tender != "Unknown" and offer.destination_type != "Unknown"
        and (offer.pricing_tier not in RESTRICTED_TIERS or offer.pricing_eligibility_confirmed)
        and offer.discounts != "Unknown" and offer.surcharges in ("None", "Included")
        and (offer.provenance.expires_at is None or offer.provenance.expires_at > at)
    )


def same_terms(primary_context, fallback_context):
    return bool(
        primary_context.service_terms_key
        and primary_context.service_terms_key == fallback_context.service_terms_key
        and primary_context.shipment_match is True and fallback_context.shipment_match is True
        and primary_context.conditions == fallback_context.conditions
    )


class USPSAdapter(MockCarrierAdapter):
    carrier = "USPS"
    config_key = "usps"

    def synthetic_quotes(self, request):
        warnings = []
        options = self.fetch(SHIPPING_OPTIONS, request, warnings)
        prices = self.fetch(DOMESTIC_PRICES, request, warnings)
        standards = self.fetch(SERVICE_STANDARDS, request, warnings)
        primary = self.read(options, SHIPPING_OPTIONS, lambda body: objects(body.get("shippingOptions")),
                            read_rate, warnings)
        fallback = self.read(prices, DOMESTIC_PRICES, lambda body: objects(body.get("rates")),
                             read_rate, warnings)
        applicable = self.read(
            standards, SERVICE_STANDARDS, lambda body: objects(body.get("standards")),
            lambda row: read_commitment(row)
            if parse_date(member(row, "mailingDate")) == request.shipping_date else [], warnings,
        )
        offers = []
        fallback_by_key = {}
        for rate in fallback:
            fallback_by_key.setdefault((rate.code, rate.tier), []).append(rate)

        as_of = max(options.retrieved_at, prices.retrieved_at) if primary and fallback else None
        for rate in primary:
            key = rate.code, rate.tier
            supplements = self.verified_supplements(standards, rate, request, applicable, warnings)
            offer = self.offer(rate, options, SHIPPING_OPTIONS, request, warnings, supplements)
            candidates = fallback_by_key.get(key, ())
            if candidates and not usable_price(offer, as_of):
                replacements = []
                for candidate in candidates:
                    primary_context = options.context.get(key, FixtureContext())
                    fallback_context = prices.context.get(key, FixtureContext())
                    if not same_terms(primary_context, fallback_context):
                        continue
                    candidate_supplements = self.verified_supplements(
                        standards, candidate, request, applicable, warnings,
                    )
                    candidate_supplements.extend(self.verified_supplements(
                        options, candidate, request, [(rate.code, rate.commitment)], warnings,
                    ))
                    replacement = self.offer(
                        candidate, prices, DOMESTIC_PRICES, request, warnings, candidate_supplements,
                    )
                    if usable_price(replacement, as_of):
                        replacements.append(replacement)
                unique = set(replacements)
                if len(unique) == 1:
                    offer = unique.pop()
                    warnings.append(f"{DOMESTIC_PRICES}: used complete matching fallback for {rate.code}.")
                else:
                    warnings.append(f"{DOMESTIC_PRICES}: no unique complete fallback with matching terms for {rate.code}.")
            offers.append(offer)

        primary_keys = {(rate.code, rate.tier) for rate in primary}
        for rate in fallback:
            if (rate.code, rate.tier) not in primary_keys:
                supplements = self.verified_supplements(standards, rate, request, applicable, warnings)
                offers.append(self.offer(rate, prices, DOMESTIC_PRICES, request, warnings, supplements))
        covered = {rate.code for rate in (*primary, *fallback)}
        for code in dict.fromkeys(code for code, _ in applicable):
            if code not in covered:
                offers.append(self.offer(
                    Rate(code, code.replace("_", " ").title(), "Unknown", None, None, None),
                    standards, SERVICE_STANDARDS, request, warnings,
                    [item for identifier, item in applicable if identifier == code],
                ))
        return self.result(offers, warnings)
