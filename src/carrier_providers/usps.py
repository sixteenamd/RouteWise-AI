"""Synthetic USPS Shipping Options, Domestic Prices and Service Standards."""

from src.carrier_providers.common import (
    MockCarrierAdapter, Rate, commitment, identifier, member, money, objects, parse_date,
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
        # The same service and tier represents a pricing alternative only once.
        # Prefer Shipping Options. Use Domestic Prices when the option has no total.
        fallback_keys = {(rate.code, rate.tier) for rate in fallback if money(rate.amount) is not None}
        primary_keys = {(rate.code, rate.tier) for rate in primary if money(rate.amount) is not None}
        offers = []
        for rates, reply, source, skipped in (
            (primary, options, SHIPPING_OPTIONS, set()),
            (fallback, prices, DOMESTIC_PRICES, primary_keys),
        ):
            for rate in rates:
                key = rate.code, rate.tier
                if key in skipped or (source == SHIPPING_OPTIONS and
                                      money(rate.amount) is None and key in fallback_keys):
                    continue
                supplements = self.verified_supplements(standards, rate, request, applicable, warnings)
                if source == DOMESTIC_PRICES:
                    supplements.extend(self.verified_supplements(
                        options, rate, request,
                        [(item.code, item.commitment) for item in primary if (item.code, item.tier) == key],
                        warnings,
                    ))
                offers.append(self.offer(rate, reply, source, request, warnings, supplements))
        covered = {rate.code for rate in (*primary, *fallback)}
        for code in dict.fromkeys(code for code, _ in applicable):
            if code not in covered:
                offers.append(self.offer(
                    Rate(code, code.replace("_", " ").title(), "Unknown", None, None, None),
                    standards, SERVICE_STANDARDS, request, warnings,
                    [item for identifier, item in applicable if identifier == code],
                ))
        return self.result(offers, warnings)
