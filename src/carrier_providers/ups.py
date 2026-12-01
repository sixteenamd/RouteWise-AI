"""Synthetic UPS Rating and Time in Transit normalization."""

from src.carrier_providers.common import (
    MockCarrierAdapter, Rate, commitment, identifier, member, objects, parse_date,
)

RATING = "UPS Rating"
TIME_IN_TRANSIT = "UPS Time in Transit"
# Explicit crosswalk for the fixture's supported small-parcel services.
TRANSIT_CODES = {"GND": "03", "1DA": "01", "2DA": "02"}
NAMES = {"03": "Ground", "01": "Next Day Air", "02": "2nd Day Air"}


def read_rates(row):
    code = identifier(member(member(row, "Service"), "Code"))
    service = NAMES.get(code, code)
    entries = [("Retail", row)]
    if isinstance(row.get("NegotiatedRateCharges"), dict):
        entries.append(("Account", row["NegotiatedRateCharges"]))
    return [
        Rate(code, service, tier, charges.get("MonetaryValue"),
             charges.get("CurrencyCode"), detail.get("Fees"))
        for tier, detail in entries
        for charges in [detail.get("TotalCharges") if isinstance(detail.get("TotalCharges"), dict) else {}]
    ]


def read_transit(row, shipping_date):
    level = identifier(member(row, "serviceLevel"))
    if level not in TRANSIT_CODES or parse_date(row.get("shipDate")) != shipping_date:
        return []
    guarantee = {"1": True, "0": False}.get(str(row.get("guaranteeIndicator")))
    days = row.get("businessTransitDays")
    return [(TRANSIT_CODES[level], commitment(
        delivery=row.get("deliveryDate"), lower=days, upper=days,
        unit="business" if days is not None else None, guarantee=guarantee,
    ))]


class UPSAdapter(MockCarrierAdapter):
    carrier = "UPS"
    config_key = "ups"

    def synthetic_quotes(self, request):
        warnings = []
        rating = self.fetch(RATING, request, warnings)
        transit = self.fetch(TIME_IN_TRANSIT, request, warnings)
        rates = self.read(rating, RATING, lambda body: objects(member(body.get("RateResponse"), "RatedShipment")),
                          read_rates, warnings)
        estimates = self.read(
            transit, TIME_IN_TRANSIT, lambda body: objects(member(body.get("emsResponse"), "services")),
            lambda row: read_transit(row, request.shipping_date), warnings,
        )
        offers = [
            self.offer(rate, rating, RATING, request, warnings,
                       self.verified_supplements(transit, rate, request, estimates, warnings))
            for rate in rates
        ]
        covered = {rate.code for rate in rates}
        for code in dict.fromkeys(code for code, _ in estimates):
            if code not in covered:
                offers.append(self.offer(
                    Rate(code, NAMES[code], "Unknown", None, None, None),
                    transit, TIME_IN_TRANSIT, request, warnings,
                    [item for identifier, item in estimates if identifier == code],
                ))
        return self.result(offers, warnings)
