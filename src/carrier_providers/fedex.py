"""Synthetic FedEx Rates and Transit Times normalization."""

from src.carrier_providers.common import (
    MockCarrierAdapter, Rate, commitment, identifier, member, objects,
)

RATES = "FedEx Rates and Transit Times"
TIERS = {"PAYOR_LIST": "Retail", "PAYOR_ACCOUNT": "Account",
         "LIST": "Retail", "ACCOUNT": "Account"}


def read_rates(row):
    code = identifier(member(row, "serviceType"))
    service = row.get("serviceName") or code
    if not isinstance(service, str):
        service = code
    commit = row.get("commit")
    commit = commit if isinstance(commit, dict) else {}
    timing = commitment(delivery=commit.get("date"), lower=commit.get("minDays"),
                        upper=commit.get("maxDays"), unit=commit.get("dayType"),
                        guarantee=commit.get("guaranteed"))
    raw = row.get("ratedShipmentDetails")
    variants = [] if raw is None else objects(raw)
    rates = [
        Rate(code, service, TIERS.get(str(detail.get("rateType")), "Unknown"),
             detail.get("totalNetCharge"), detail.get("currency"), detail.get("fees"), timing)
        for detail in variants if isinstance(detail, dict)
    ]
    return rates or [Rate(code, service, "Unknown", None, None, None, timing)]


class FedExAdapter(MockCarrierAdapter):
    carrier = "FedEx"
    config_key = "fedex"

    def synthetic_quotes(self, request):
        warnings = []
        reply = self.fetch(RATES, request, warnings)
        rates = self.read(reply, RATES, lambda body: objects(member(body.get("output"), "rateReplyDetails")),
                          read_rates, warnings)
        return self.result([self.offer(rate, reply, RATES, request, warnings) for rate in rates], warnings)
