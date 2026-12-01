"""User-entered carrier quotes and deterministic, within-group rankings."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

CARRIER_TOOLS = {
    "USPS": "https://postcalc.usps.com/",
    "UPS": "https://wwwapps.ups.com/ctc/request?loc=en_US",
    "FedEx": "https://www.fedex.com/en-us/online/rating.html",
}
GUARANTEES = ("Unknown", "Explicitly not guaranteed", "Carrier-stated · unverified")
VERIFIED_GUARANTEE = "Verified under applicable terms"
CONDITIONS = {
    "pricing_tier": ("Unknown", "Retail", "Commercial published", "Account"),
    "tender": ("Unknown", "Drop-off", "Pickup"),
    "destination_type": ("Unknown", "Residential", "Commercial"),
    "discounts": ("Unknown", "None", "Included and eligible"),
    "surcharges": ("Unknown", "None", "Included", "Omitted"),
    "cutoff": ("Unknown", "Tender before applicable cutoff", "Source states no cutoff"),
    "calendar": ("Unknown", "Mon–Fri except U.S. federal holidays",
                 "Mon–Sat except U.S. federal holidays"),
}
REQUIRED_CONDITIONS = ("pricing_tier", "tender", "destination_type", "discounts", "surcharges")
GROUP_CONDITIONS = ("tender", "destination_type")
RESTRICTED_TIERS = ("Commercial published", "Account")
CONDITION_NAMES = {
    "pricing_tier": "pricing tier", "tender": "pickup or drop-off",
    "destination_type": "destination type", "discounts": "discount eligibility",
    "surcharges": "surcharges", "cutoff": "tender cutoff", "calendar": "service calendar",
}
SHIPMENT_FIELDS = ("origin_zip", "destination_zip", "weight", "length", "width", "height",
                   "shipping_date", "mode")


def shipment_identity(shipment):
    return tuple(shipment[field] for field in SHIPMENT_FIELDS)


@dataclass(frozen=True)
class Provenance:
    channel: str = "User-supplied"
    verification: str = "Unverified"
    reference: str | None = None
    retrieved_at: datetime | None = None
    expires_at: datetime | None = None


@dataclass(frozen=True)
class GuaranteeEvidence:
    status: str = GUARANTEES[0]
    reference: str | None = None
    conditions: tuple[str, ...] = ()
    exclusions: tuple[str, ...] = ()
    applicability_checked: bool = False

ESTIMATE_TYPES = ("Not provided", "Estimated delivery date", "Calendar-day window", "Business-day window")


@dataclass(frozen=True)
class Quote:
    carrier: str
    service: str
    total: Decimal | None
    complete_total: bool
    shipping_date: date
    obtained: date
    guarantee: str
    terms: str
    qualifications: str
    estimate_type: str
    delivery_date: date | None = None
    lower: int | None = None
    upper: int | None = None
    identity: tuple | None = None
    package_confirmed: bool = False
    pricing_eligibility_confirmed: bool = False
    pricing_tier: str = "Unknown"
    tender: str = "Unknown"
    destination_type: str = "Unknown"
    discounts: str = "Unknown"
    surcharges: str = "Unknown"
    cutoff: str = "Unknown"
    calendar: str = "Unknown"
    currency: str = "USD"
    included_fees: tuple[tuple[str, Decimal], ...] = ()
    provenance: Provenance = Provenance()
    guarantee_evidence: GuaranteeEvidence = GuaranteeEvidence()

    @property
    def guarantee_status(self):
        evidence = self.guarantee_evidence
        if self.provenance.channel == "Official carrier API" and self.provenance.verification == "Authenticated":
            if (evidence.status == VERIFIED_GUARANTEE and evidence.reference
                    and evidence.applicability_checked):
                return VERIFIED_GUARANTEE
        if evidence.status == VERIFIED_GUARANTEE or self.guarantee == VERIFIED_GUARANTEE:
            return GUARANTEES[2]
        if evidence.status in GUARANTEES[1:]:
            return evidence.status
        return self.guarantee if self.guarantee in GUARANTEES else GUARANTEES[0]

    @property
    def source(self):
        return self.provenance.reference or CARRIER_TOOLS[self.carrier]

    @property
    def delivery_label(self):
        if self.estimate_type == ESTIMATE_TYPES[1]:
            return self.delivery_date.isoformat()
        if self.estimate_type in ESTIMATE_TYPES[2:]:
            unit = "calendar" if self.estimate_type == ESTIMATE_TYPES[2] else "business"
            return f"{self.lower}–{self.upper} {unit} days"
        return "Not provided"

    @property
    def transit(self):
        if self.estimate_type == ESTIMATE_TYPES[1]:
            days = (self.delivery_date - self.shipping_date).days
            return days, days
        return self.upper, self.lower


def create_quote(*, carrier, service, total_text, complete_total, shipping_date,
                 obtained, guarantee, estimate_type, shipment, package_confirmed=False,
                 pricing_eligibility_confirmed=False,
                 qualifications="", delivery_date=None, lower=None, upper=None,
                 today=None, **conditions):
    today = today or date.today()
    if carrier not in CARRIER_TOOLS or not service.strip():
        raise ValueError("Select a carrier and enter the service name.")
    if len(service) > 80 or len(qualifications) > 300:
        raise ValueError("Keep the service name and notes within their stated limits.")
    if shipping_date is None or obtained is None:
        raise ValueError("Confirm the shipping date and the date the quote was obtained.")
    if obtained > today or obtained > shipping_date:
        raise ValueError("The quote date must be today or earlier and on or before the shipping date.")
    if guarantee not in GUARANTEES or estimate_type not in ESTIMATE_TYPES:
        raise ValueError("Select a supported estimate and guarantee status.")
    total = None
    if total_text.strip():
        try:
            total = Decimal(total_text.strip())
            if not total.is_finite() or not 0 <= total <= 100_000 or total != total.quantize(Decimal("0.01")):
                raise ValueError
        except (InvalidOperation, ValueError):
            raise ValueError("Enter a USD amount from 0 to 100,000 with at most two decimal places.") from None
    if estimate_type == ESTIMATE_TYPES[1] and (delivery_date is None or delivery_date < shipping_date):
        raise ValueError("Enter an estimated delivery date on or after the shipping date.")
    if estimate_type in ESTIMATE_TYPES[2:] and (
        type(lower) is not int or type(upper) is not int or not 0 <= lower <= upper <= 365
    ):
        raise ValueError("Enter both window endpoints in order, from 0 to 365 days.")

    if any(field not in CONDITIONS or value not in CONDITIONS[field]
           for field, value in conditions.items()):
        raise ValueError("Select supported quote conditions.")

    return Quote(
        carrier, service.strip(), total, complete_total and total is not None,
        shipping_date, obtained, guarantee, "", qualifications.strip(), estimate_type,
        delivery_date if estimate_type == ESTIMATE_TYPES[1] else None,
        lower if estimate_type in ESTIMATE_TYPES[2:] else None,
        upper if estimate_type in ESTIMATE_TYPES[2:] else None,
        identity=shipment_identity(shipment), package_confirmed=package_confirmed,
        pricing_eligibility_confirmed=pricing_eligibility_confirmed,
        provenance=Provenance(reference=CARRIER_TOOLS[carrier], retrieved_at=datetime.now(timezone.utc)),
        guarantee_evidence=GuaranteeEvidence(
            status=guarantee, conditions=(qualifications.strip(),) if qualifications.strip() else ()
        ),
        **conditions,
    )


@dataclass(frozen=True)
class Comparison:
    quote: Quote
    group: tuple | None
    rank: int | None
    reason: str
    score: Decimal | None = None
    price_contribution: Decimal | None = None
    delivery_contribution: Decimal | None = None


def compare_quotes(quotes, shipment, *, guaranteed_only=False, now=None):
    """Rank only pairs/groups sharing scope. Equal keys share a rank."""
    priority = shipment["priority"]
    now = now or datetime.now(timezone.utc)
    if priority not in ("Cheapest", "Fastest", "Balanced"):
        raise ValueError("Unsupported comparison preference.")
    rows, groups = [], defaultdict(list)
    uses_delivery = priority != "Cheapest"
    for quote in quotes:
        reason = ""
        required = list(REQUIRED_CONDITIONS)
        if uses_delivery:
            required.append("cutoff")
            if quote.estimate_type == ESTIMATE_TYPES[3]:
                required.append("calendar")
        missing = [CONDITION_NAMES[field] for field in required if getattr(quote, field) == "Unknown"]
        if quote.shipping_date != shipment["shipping_date"]:
            reason = "Different shipping date"
        elif quote.identity != shipment_identity(shipment) or not quote.package_confirmed:
            reason = "Shipment and package match not confirmed"
        elif quote.provenance.expires_at and quote.provenance.expires_at <= now:
            reason = "Quote has expired"
        elif guaranteed_only and quote.guarantee_status != VERIFIED_GUARANTEE:
            reason = "Applicable guarantee not verified"
        elif quote.pricing_tier in RESTRICTED_TIERS and not quote.pricing_eligibility_confirmed:
            reason = "Confirm eligibility for this account or commercial rate"
        elif quote.surcharges == "Omitted":
            reason = "Applicable surcharges omitted"
        elif not quote.complete_total or quote.total is None or quote.currency != "USD":
            reason = "Complete USD total missing or unconfirmed"
        elif uses_delivery and quote.estimate_type == ESTIMATE_TYPES[0]:
            reason = "Documented delivery estimate missing"
        elif missing:
            reason = "Confirm " + ", ".join(missing)
        if reason:
            rows.append(Comparison(quote, None, None, reason))
        else:
            # Pricing facts determine applicability. Once confirmed, compare the actual totals.
            group = tuple(getattr(quote, field) for field in GROUP_CONDITIONS)
            if uses_delivery:
                group += (quote.estimate_type, quote.cutoff)
                if quote.estimate_type == ESTIMATE_TYPES[3]:
                    group += (quote.calendar,)
            groups[group].append(quote)

    for group, candidates in groups.items():
        if len(candidates) < 2:
            rows.append(Comparison(candidates[0], group, None, "No comparable peer with matching conditions"))
            continue
        scores, contributions = {}, {}
        if priority == "Balanced":
            costs = [quote.total for quote in candidates]
            days = [Decimal(quote.transit[0]) for quote in candidates]

            def normalized(value, values):
                low, high = min(values), max(values)
                return (value - low) / (high - low) if low != high else Decimal(0)

            for quote, cost, day in zip(candidates, costs, days):
                price = Decimal("0.60") * normalized(cost, costs)
                time = Decimal("0.40") * normalized(day, days)
                contributions[quote] = (price, time)
                scores[quote] = price + time


        keys = [(scores[quote] if priority == "Balanced" else
                 quote.total if priority == "Cheapest" else quote.transit, quote)
                for quote in candidates]
        previous = None
        for position, (key, quote) in enumerate(sorted(keys, key=lambda item: item[0]), 1):
            if key != previous:
                rank = position
            rows.append(Comparison(quote, group, rank, "", scores.get(quote), *contributions.get(quote, (None, None))))
            previous = key

    return sorted(rows, key=lambda row: (row.rank is None, row.group or (), row.rank or 0))
