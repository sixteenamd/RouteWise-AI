"""User-entered carrier quotes and deterministic, within-group rankings."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

CARRIER_TOOLS = {
    "USPS": "https://postcalc.usps.com/",
    "UPS": "https://wwwapps.ups.com/ctc/request?loc=en_US",
    "FedEx": "https://www.fedex.com/en-us/online/rating.html",
}
GUARANTEES = ("Not stated", "Not guaranteed", "Guarantee stated by source")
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

    @property
    def source(self):
        return CARRIER_TOOLS[self.carrier]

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
                 obtained, guarantee, terms, qualifications, estimate_type,
                 delivery_date=None, lower=None, upper=None, today=None):
    today = today or date.today()
    if carrier not in CARRIER_TOOLS or not service.strip():
        raise ValueError("Select a carrier and enter the service name.")
    if len(service) > 80 or len(terms) > 60 or len(qualifications) > 300:
        raise ValueError("Keep the service name, terms and notes within their stated limits.")
    if obtained > today or obtained > shipping_date:
        raise ValueError("The quote date must be today or earlier and on or before the shipping date.")
    if guarantee not in GUARANTEES or estimate_type not in ESTIMATE_TYPES:
        raise ValueError("Select a supported estimate and guarantee status.")
    if guarantee == GUARANTEES[2] and not qualifications.strip():
        raise ValueError("Enter the source’s guarantee qualifications.")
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

    return Quote(
        carrier, service.strip(), total, complete_total and total is not None,
        shipping_date, obtained, guarantee, terms.strip(), qualifications.strip(), estimate_type,
        delivery_date if estimate_type == ESTIMATE_TYPES[1] else None,
        lower if estimate_type in ESTIMATE_TYPES[2:] else None,
        upper if estimate_type in ESTIMATE_TYPES[2:] else None,
    )


@dataclass(frozen=True)
class Comparison:
    quote: Quote
    group: tuple | None
    rank: int | None
    reason: str
    score: Decimal | None = None


def compare_quotes(quotes, priority, shipping_date):
    """Rank only pairs/groups sharing scope. Equal keys share a rank."""
    if priority not in ("Cheapest", "Fastest", "Balanced"):
        raise ValueError("Unsupported comparison preference.")
    rows, groups = [], defaultdict(list)
    uses_price = priority != "Fastest"
    uses_delivery = priority != "Cheapest"
    for quote in quotes:
        reason = ""
        if quote.shipping_date != shipping_date:
            reason = "Different shipping date"
        elif not quote.terms:
            reason = "Comparable conditions not specified"
        elif uses_price and not quote.complete_total:
            reason = "Complete USD total missing or unconfirmed"
        elif uses_delivery and quote.estimate_type == ESTIMATE_TYPES[0]:
            reason = "Documented delivery estimate missing"
        if reason:
            rows.append(Comparison(quote, None, None, reason))
        else:
            group = (quote.terms.casefold(), quote.guarantee)
            if uses_delivery:
                group += (quote.estimate_type,)
            groups[group].append(quote)

    for group, candidates in groups.items():
        if len(candidates) < 2:
            rows.append(Comparison(candidates[0], group, None, "No comparable peer"))
            continue
        scores = {}
        if priority == "Balanced":
            costs = [quote.total for quote in candidates]
            days = [Decimal(quote.transit[0]) for quote in candidates]

            def normalized(value, values):
                low, high = min(values), max(values)
                return (value - low) / (high - low) if low != high else Decimal(0)

            scores = {
                quote: (Decimal("0.60") * normalized(cost, costs)
                        + Decimal("0.40") * normalized(day, days))
                for quote, cost, day in zip(candidates, costs, days)
            }

        keys = [(scores[quote] if priority == "Balanced" else
                 quote.total if priority == "Cheapest" else quote.transit, quote)
                for quote in candidates]
        previous = None
        for position, (key, quote) in enumerate(sorted(keys, key=lambda item: item[0]), 1):
            if key != previous:
                rank = position
            rows.append(Comparison(quote, group, rank, "", scores.get(quote)))
            previous = key

    return sorted(rows, key=lambda row: (row.rank is None, row.group or (), row.rank or 0))
