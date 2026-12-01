"""Shared fixture transport boundary and conservative offer normalization."""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Callable, Mapping

from src.carrier_adapter import CarrierConfig, QuoteRequest, QuoteResponse
from src.carrier_quotes import CONDITIONS, ESTIMATE_TYPES, GUARANTEES, GuaranteeEvidence, Provenance, Quote

MOCK_PROVENANCE = "Synthetic carrier fixture"


@dataclass(frozen=True)
class FixtureContext:
    """Synthetic evidence about a single rate, separate from the provider payload."""

    shipment_match: bool = False
    complete_price: bool = False
    pricing_eligible: bool = False
    conditions: Mapping[str, str] = field(default_factory=dict)
    terms_reference: str | None = None
    guarantee_applicable: bool = False
    suspended: bool = False
    exclusions: tuple[str, ...] = ()
    guarantee_conditions: tuple[str, ...] = ()
    expires_at: datetime | None = None
    service_terms_key: str | None = None


@dataclass(frozen=True)
class FixtureResponse:
    status: int
    body: dict
    retrieved_at: datetime
    context: Mapping[tuple[str, str], FixtureContext] = field(default_factory=dict)


FixtureTransport = Callable[[str, QuoteRequest], FixtureResponse]


@dataclass(frozen=True)
class Commitment:
    estimate: tuple = (ESTIMATE_TYPES[0], None, None, None)
    guarantee: bool | None = None
    valid: bool = True


@dataclass(frozen=True)
class Rate:
    code: str
    service: str
    tier: str
    amount: object
    currency: object
    fees: object
    commitment: Commitment = Commitment()


class SchemaError(ValueError):
    """A synthetic provider payload does not match the documented fixture schema."""


def objects(raw):
    if not isinstance(raw, list):
        raise SchemaError("Expected a list of provider records.")
    return raw


def member(raw, key):
    if not isinstance(raw, dict):
        raise SchemaError("Expected an object in provider payload.")
    return raw.get(key)


def identifier(raw):
    if not isinstance(raw, str) or not raw.strip():
        raise SchemaError("Missing provider service identifier.")
    return raw


def money(raw):
    try:
        value = Decimal(str(raw))
        if value.is_finite() and 0 <= value <= 100_000 and value == value.quantize(Decimal(".01")):
            return value
    except (InvalidOperation, ValueError):
        pass
    return None


def parse_date(raw):
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise SchemaError("Invalid date value in provider response.")
    try:
        return date.fromisoformat(raw)
    except ValueError as error:
        raise SchemaError("Invalid date value in provider response.") from error


def commitment(*, delivery=None, lower=None, upper=None, unit=None, guarantee=None):
    try:
        parsed = parse_date(delivery)
    except SchemaError:
        return Commitment(valid=False)
    if parsed:
        estimate = (ESTIMATE_TYPES[1], parsed, None, None)
    elif (type(lower) is int and type(upper) is int and 0 <= lower <= upper <= 365
          and unit in ("calendar", "business")):
        estimate = (ESTIMATE_TYPES[2 if unit == "calendar" else 3], None, lower, upper)
    else:
        if any(value is not None for value in (lower, upper, unit)):
            return Commitment(valid=False)
        estimate = Commitment().estimate
    return Commitment(estimate, guarantee if type(guarantee) is bool else None)


class MockCarrierAdapter:
    carrier = ""
    config_key = ""

    def __init__(self, config=None, transport=None):
        self.config = config or CarrierConfig()
        self.transport = transport

    def quotes(self, request):
        if getattr(self.config, self.config_key) is not True:
            return QuoteResponse(unavailable_reason=f"{self.carrier} adapter is disabled.")
        if self.transport is None:
            return QuoteResponse(unavailable_reason="No synthetic transport configured. Live access is unsupported.")
        return self.synthetic_quotes(request)

    def fetch(self, operation, request, warnings):
        try:
            reply = self.transport(operation, request)
        except TimeoutError:
            warnings.append(f"{operation}: request timed out.")
            return None
        except OSError:
            warnings.append(f"{operation}: transport unavailable.")
            return None
        if (not isinstance(reply, FixtureResponse) or not isinstance(reply.body, dict)
                or not isinstance(reply.retrieved_at, datetime) or reply.retrieved_at.utcoffset() is None):
            warnings.append(f"{operation}: unsupported fixture response schema.")
            return None
        if reply.status in (401, 403):
            warnings.append(f"{operation}: authorization failed.")
        elif reply.status == 429:
            warnings.append(f"{operation}: rate limited (HTTP 429).")
        elif reply.status != 200:
            warnings.append(f"{operation}: provider response unavailable.")
        else:
            return reply
        return None

    def read(self, reply, operation, records, parse, warnings):
        if reply is None:
            return []
        try:
            rows = records(reply.body)
        except SchemaError:
            warnings.append(f"{operation}: unsupported response schema.")
            return []
        results = []
        for row in rows:
            try:
                results.extend(parse(row))
            except SchemaError:
                warnings.append(f"{operation}: some records were not usable.")
        return results

    @staticmethod
    def shipment_matches(context, request):
        return context.shipment_match is True and all(
            context.conditions.get(field) == getattr(request, field)
            for field in ("tender", "destination_type")
        )

    def verified_supplements(self, reply, rate, request, entries, warnings):
        matched = [item for code, item in entries if code == rate.code]
        if not matched:
            return []
        context = reply.context.get((rate.code, rate.tier), FixtureContext())
        if not self.shipment_matches(context, request):
            warnings.append(f"{self.carrier}: supplemental shipment assumptions did not match.")
            return []
        return matched

    def offer(self, rate, reply, source, request, warnings, supplements=()):
        context = reply.context.get((rate.code, rate.tier), FixtureContext())
        evidence = (rate.commitment, *supplements)
        estimates = {item.estimate for item in evidence if item.estimate[0] != ESTIMATE_TYPES[0]}
        invalid = any(not item.valid for item in evidence)
        if invalid:
            warnings.append(f"{source}: invalid delivery fields for {rate.code}.")
        conflicting = len(estimates) > 1
        if conflicting:
            warnings.append(f"{source}: conflicting delivery commitments for {rate.code}.")
        estimate, delivery, lower, upper = next(iter(estimates)) if len(estimates) == 1 else Commitment().estimate
        if delivery is not None and delivery < request.shipping_date:
            warnings.append(f"{source}: delivery predates shipping for {rate.code}.")
            estimate, delivery, lower, upper = Commitment().estimate
            conflicting = True
        statements = {item.guarantee for item in evidence if item.guarantee is not None}
        status = GUARANTEES[0]
        if len(statements) > 1:
            warnings.append(f"{source}: conflicting guarantee statements for {rate.code}.")
        if context.suspended or context.exclusions or statements == {False}:
            status = GUARANTEES[1]
        elif statements == {True}:
            # Even an otherwise eligible simulation cannot prove a real guarantee.
            status = GUARANTEES[2]
        guarantee = GuaranteeEvidence(
            status=status, reference=context.terms_reference,
            conditions=context.guarantee_conditions, exclusions=context.exclusions,
            applicability_checked=bool(context.terms_reference and context.guarantee_applicable
                                       and estimate != ESTIMATE_TYPES[0]
                                       and self.shipment_matches(context, request)
                                       and not invalid and not conflicting and not context.suspended and not context.exclusions
                                       and statements == {True}),
        )
        fees = []
        fees_valid = isinstance(rate.fees, list)
        if fees_valid:
            for row in rate.fees:
                name = row.get("type") if isinstance(row, dict) else None
                value = money(row.get("amount")) if isinstance(row, dict) else None
                if not isinstance(name, str) or not name or value is None:
                    fees_valid = False
                    continue
                fees.append((name, value))

        conditions = {
            field: context.conditions[field] for field, values in CONDITIONS.items()
            if field != "pricing_tier" and context.conditions.get(field) in values
        }
        # A provider's altered tender/address assumptions cannot be bound to the request.
        shipment_match = self.shipment_matches(context, request)
        amount = money(rate.amount)
        currency = rate.currency if isinstance(rate.currency, str) else "Unknown"
        if amount is None or not fees_valid or not context.complete_price:
            warnings.append(f"{source}: incomplete price for {rate.code}.")
        if estimate == ESTIMATE_TYPES[0] and not conflicting:
            warnings.append(f"{source}: delivery estimate unavailable for {rate.code}.")
        return Quote(
            carrier=self.carrier, service=rate.service, total=amount,
            complete_total=bool(context.complete_price is True and amount is not None and fees_valid),
            shipping_date=request.shipping_date, obtained=reply.retrieved_at.date(),
            guarantee=status, terms="", qualifications="", estimate_type=estimate,
            delivery_date=delivery, lower=lower, upper=upper,
            identity=(request.origin_zip, request.destination_zip, request.weight_lb,
                      *request.dimensions_in, request.shipping_date, request.shipping_mode),
            package_confirmed=shipment_match,
            pricing_eligibility_confirmed=context.pricing_eligible is True,
            pricing_tier=rate.tier, currency=currency, included_fees=tuple(fees),
            provenance=Provenance(MOCK_PROVENANCE, "Simulated", source,
                                  reply.retrieved_at,
                                  context.expires_at if isinstance(context.expires_at, datetime)
                                  and context.expires_at.utcoffset() is not None else None),
            guarantee_evidence=guarantee, **conditions,
        )

    @staticmethod
    def result(offers, warnings):
        return QuoteResponse(tuple(offers), None if offers else "No usable synthetic offers.",
                             tuple(dict.fromkeys(warnings)))
