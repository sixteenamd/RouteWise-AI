"""Read-only aggregates over the current viewer's My Shipments evidence."""

from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from statistics import mean, median, quantiles

from src.education.analytics import history_facts, present
from src.education.demo_history import AS_OF
from src.education.tracking import tracking_records
from src.us_simulation.simulator import LOCATIONS, SERVICE_DAYS

CARRIERS = sorted({c for c, _ in SERVICE_DAYS})
SERVICES = sorted({s for _, s in SERVICE_DAYS})
# The field determines eligibility for each statistic.
METRICS = {
    "average": ("paid", "Mean payment", "$"),
    "total": ("paid", "Recorded spend", "$"),
    "median": ("paid", "Median payment", "$"),
    "minimum": ("paid", "Lowest payment", "$"),
    "maximum": ("paid", "Highest payment", "$"),
    "monthly": ("paid", "Mean spend per active paid month", "$"),
    "per_lb": ("paid", "Paid per lb", "$"),
    "outliers": ("paid", "High outliers", "count"),
    "quote": ("quote", "Mean entered quote", "$"),
    "estimate": ("estimated", "Mean educational estimate", "$"),
    "volume": ("id", "Shipments", "count"),
    "weight": ("weight", "Mean weight", "lb"),
    "dimensions": ("length", "Mean length", "in"),
    "days": ("actual_days", "Mean transit", "days"),
    "late": ("customer_on_time", "Missed requested date", "%"),
    "reliability": ("customer_on_time", "Met requested date", "%"),
    "commitment": ("on_time", "Met carrier commitment", "%"),
    "error": ("absolute_error", "Mean absolute error", "days"),
    "coverage": ("interval_covered", "Prediction interval coverage", "%"),
    "risk": ("risk", "Mean simulated service risk", "%"),
    "strategy": ("id", "Shipment review", "count"),
}
OPTIONS = dict(
    metric=list(METRICS),
    group=[
        "carrier",
        "service",
        "month",
        "destination",
        "origin",
        "route",
        "weather",
        "season",
        "stage",
        "price_band",
    ],
    carrier=CARRIERS,
    other=CARRIERS,
    service=SERVICES,
    origin=list(LOCATIONS),
    destination=list(LOCATIONS),
    period=["last_month", "this_month", "previous_month", "last_year"],
    status=["delivered", "active", "missed", "paid"],
    sort=["asc", "desc"],
    scenario=["percent_change", "extra_packages", "cut_per_package", "switch", "annual"],
)


@dataclass(frozen=True)
class Query:
    metric: str
    group: str | None = None
    carrier: str | None = None
    other: str | None = None
    service: str | None = None
    origin: str | None = None
    destination: str | None = None
    period: str | None = None
    start: str | None = None
    end: str | None = None
    status: str | None = None
    sort: str | None = None
    scenario: str | None = None
    amount: float | None = None

    def __post_init__(self):
        for key, choices in OPTIONS.items():
            value = getattr(self, key)
            if value not in choices and (value is not None or key == "metric"):
                raise ValueError(key)
        for day in (self.start, self.end):
            if day is not None and date.fromisoformat(day).isoformat() != day:
                raise ValueError("date")
        if (self.start and self.end and self.start > self.end) or (self.period and (self.start or self.end)):
            raise ValueError("period")
        if self.other and (
            not self.carrier or self.other == self.carrier or self.group not in (None, "carrier")
        ):
            raise ValueError("comparison")
        if self.service and self.carrier and (self.carrier, self.service) not in SERVICE_DAYS:
            raise ValueError("service")
        limits = {
            "percent_change": (-100, 1000),
            "extra_packages": (1, 100000),
            "cut_per_package": (0, 10000),
        }
        if self.scenario in limits:
            low, high = limits[self.scenario]
            n = self.amount
            if (
                type(n) not in (float, int)
                or not low <= n <= high
                or (self.scenario == "extra_packages" and n != int(n))
            ):
                raise ValueError("amount")
        elif self.amount is not None:
            raise ValueError("unexpected amount")

    def filters(self):
        return {k: v for k, v in asdict(self).items() if v is not None}


def fmt(metric, value):
    unit = METRICS[metric][2]
    if value is None:
        return "unavailable"
    if unit == "$":
        return f"${value:,.2f}"
    if unit == "%":
        return f"{value:.1%}"
    return str(value) if unit == "count" else f"{value:.2f} {unit}"


def value_for(metric, rows):
    if not rows:
        return None
    values = present(rows, METRICS[metric][0])
    if metric in ("volume", "strategy"):
        return len(rows)
    if metric == "monthly":
        return sum(values) / len({r["month"] for r in rows})
    if metric == "per_lb":
        return sum(values) / sum(r["weight"] for r in rows)
    if metric == "late":
        return 1 - mean(values)
    if metric == "outliers":
        if len(rows) < 4:
            return None
        q1, _, q3 = quantiles(values, method="inclusive")
        return sum(x > q3 + 1.5 * (q3 - q1) for x in values)
    return {"maximum": max, "minimum": min, "total": sum, "median": median}.get(metric, mean)(values)


def describe(metric, rows):
    if not rows:
        return "No eligible observations."
    value = value_for(metric, rows)
    label = METRICS[metric][1]
    if metric in ("average", "total"):
        other = "total" if metric == "average" else "average"
        unit = "per paid shipment" if metric == "average" else "in recorded payments"
        return (
            f"{fmt(metric, value)} {unit} across {len(rows)} shipments with payments "
            f"({other} {fmt(metric, value_for(other, rows))})."
        )
    detail = ""

    if metric == "dimensions":
        detail = (
            f" × {mean(present(rows, 'width')):.2f} × {mean(present(rows, 'height')):.2f} in (mean L × W × H)"
        )
    if metric == "error":
        detail = f" · mean predicted {mean(present(rows, 'modeled_days')):.2f} vs actual {mean(present(rows, 'actual_days')):.2f} days"
    if metric == "monthly":
        detail = f" · {len({r['month'] for r in rows})} months with payments, including partial months"
    if metric == "outliers":
        detail = " · above Q3 + 1.5 × IQR, requires four payments"
    if metric in ("late", "reliability"):
        detail = f" · {sum(not r['customer_on_time'] for r in rows)} missed, based on customer dates only"
    return f"{label} {fmt(metric, value)}{detail} (n={len(rows)})."


def select(records, facts, q, today):
    first = today.replace(day=1)
    previous = (first - timedelta(days=1)).replace(day=1)
    earlier = (previous - timedelta(days=1)).replace(day=1)
    windows = {
        "last_month": (previous, first - timedelta(days=1)),
        "this_month": (first, today),
        "previous_month": (earlier, first - timedelta(days=1)),
        "last_year": (date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)),
    }
    start, end = windows.get(q.period, (q.start or "", q.end or "9999-12-31"))
    result = []
    for record, r in zip(records, facts):
        if not str(start) <= r["ship_date"] <= str(end):
            continue
        origin = record.get("origin_state") or "Unknown"
        estimate = record.get("original_price_estimate") or {}
        if estimate.get("basis") == "User-entered quote":
            r["estimated"] = None
        r.update(
            origin=origin,
            route=f"{origin} → {r['destination'] or 'Unknown'}",
            weather=record["weather"],
            risk=record["delay_risk"],
            quote=record["price"]
            if record["price_basis"] == "User-entered quote"
            else estimate.get("amount")
            if estimate.get("basis") == "User-entered quote"
            else None,
            season=("Winter", "Spring", "Summer", "Autumn")[int(r["month"][5:]) % 12 // 3],
        )
        r.update({k: record["shipment"][k] for k in ("weight", "length", "width", "height")})
        if q.carrier and r["carrier"] not in (q.carrier, q.other):
            continue
        if any(getattr(q, k) and getattr(q, k) != r[k] for k in ("service", "origin", "destination")):
            continue
        if (
            q.status
            and not dict(
                delivered=r["completed"],
                active=r["active"],
                missed=r["customer_on_time"] is False,
                paid=r["paid"] is not None,
            )[q.status]
        ):
            continue
        if r["paid"] is not None:
            p = r["paid"]
            r["price_band"] = (
                "Under $25" if p < 25 else "$25–49.99" if p < 50 else "$50–99.99" if p < 100 else "$100+"
            )
        result.append(r)
    return result


def comparison(metric, first, second, a, b):
    if a is None or b is None:
        return f"Insufficient evidence to compare {first} and {second}."
    delta = a - b
    pct = f"{delta / b:+.1%}" if b else "relative change undefined from zero"
    if METRICS[metric][2] == "%":
        return f"{first} minus {second} is {delta*100:+.1f} percentage points ({pct} relative to {second})."
    return f"{first} minus {second} is {'−' if delta < 0 else '+'}{fmt(metric, abs(delta))} ({pct} relative to {second})."


def scenario(q, rows):
    paid = present(rows, "paid")
    if q.scenario in ("switch", "annual"):
        return (
            "I can’t establish switch or annual savings from different shipment mixes. Match the same lane, "
            "box, weight and deadline with eligible all-in quotes for both services and supply annual volume."
        )
    if not paid:
        return "A scenario needs recorded payments to establish a baseline."
    if q.scenario == "extra_packages":
        return (
            f"Hypothetical extra spend ${mean(paid) * q.amount:,.2f} for {int(q.amount)} additional packages "
            f"at the same mean payment of ${mean(paid):,.2f}. This excludes regular volume."
        )
    if q.scenario == "cut_per_package":
        change = -sum(min(p, q.amount) for p in paid)
        assumption = f"${q.amount:,.2f} less per paid shipment, floored at zero"
    else:
        change = sum(paid) * q.amount / 100
        assumption = f"{q.amount:+g}% at fixed volume"
    return (
        f"Hypothetical {'savings' if change < 0 else 'increase'} of ${abs(change):,.2f} "
        f"on ${sum(paid):,.2f} → ${sum(paid) + change:,.2f}, assuming {assumption}."
    )


def review(rows):
    paid = present(rows, "paid")
    outcomes = present(rows, "customer_on_time")
    lines = [
        f"Review of {len(rows)} shipments. "
        + (
            f"${sum(paid):,.2f} recorded across {len(paid)} payments."
            if paid
            else "No recorded payments. Capture final charges separately from quotes."
        )
    ]
    if paid:
        lanes = defaultdict(float)
        for r in rows:
            if r["paid"] is not None:
                lanes[r["route"]] += r["paid"]
        lane = max(lanes, key=lanes.get)
        lines.append(
            f"Audit {lane} first (${lanes[lane]:,.2f} in payments). Compare packed dimensions and all-in ground quotes on equivalent deadlines."
        )
    lines.append(
        (
            f"{outcomes.count(False)} of {len(outcomes)} recorded deliveries missed the requested date. "
            "Review cutoff times on missed lanes."
            if outcomes
            else "Capture requested and delivered dates to measure reliability."
        )
    )
    lines.append(
        f"{len(rows) - len(paid)} missing payments and {len(rows) - len(present(rows, 'on_time'))} unscored carrier commitments. "
        "Reconcile invoices and record commitments before changing carriers."
    )
    return lines


def analyze(store, q):
    """Only the bounded claims go to the provider. Keep table and detailed dates local."""
    records = store.records()
    today = AS_OF if store.demo else date.today()
    rows = select(records, history_facts(records, tracking_records(store)), q, today)
    metric = q.metric
    field, label, unit = METRICS[metric]
    group = "carrier" if q.other else q.group
    included = [r for r in rows if r[field] is not None]
    dates = [r["ship_date"] for r in rows]
    source = "Fictional Summit Goods" if store.demo else "Personal My Shipments"
    details = [
        source,
        " · ".join(f"{k}={v}" for k, v in q.filters().items()),
        f"{len(records)} saved · {len(rows)} matching · {len(included)} included · {len(rows) - len(included)} missing for this metric.",
        f"{label} uses {field} where recorded. Payments include zero and exclude quotes and estimates.",
    ]
    if dates:
        details.append(
            f"Ship dates {min(dates)} through {max(dates)}. End periods can be partial. Missing months are unknown."
        )
    buckets = defaultdict(list)
    for r in rows:
        subset = buckets[r.get(group) or "All"]
        if r[field] is not None:
            subset.append(r)
    if q.other:
        buckets.setdefault(q.carrier, [])
        buckets.setdefault(q.other, [])
    values = {key: value_for(metric, subset) for key, subset in buckets.items()}
    keys = (
        sorted(values)
        if group == "month" and not q.sort
        else sorted(
            values, key=lambda k: (values[k] is None, (1 if q.sort == "asc" else -1) * (values[k] or 0))
        )
    )
    if q.other:
        keys = [q.carrier, q.other]
    table = [{"Group": k, "Included": len(buckets[k]), label + f" ({unit})": values[k]} for k in keys]
    if not included:
        why = (
            "No recorded payments. No actual payments match this selection. Enter the final paid amount, including zero if applicable."
            if field == "paid"
            else f"No matching evidence for {label}. "
            + {
                "id": "Save a shipment or broaden the filters.",
                "on_time": "Record the original commitment and a delivery scan.",
                "customer_on_time": "Record both the requested and actual delivery dates.",
                "interval_covered": "A saved prediction interval and valid transit events are required.",
                "actual_days": "Record acceptance and delivery scans.",
                "absolute_error": "Pair the original prediction with acceptance and delivery scans.",
            }.get(field, "Check the filters and saved fields.")
        )
        lines = [why if records else f"Your history is empty. {why}"]
    elif metric == "strategy":
        lines = review(included)
    elif group:
        visible = keys[-2:] if group == "month" and not q.sort else keys[:6]
        lines = [f"{key} · {describe(metric, buckets[key])}" for key in visible]
        if group == "month" and len(keys) > 1 and not q.sort:
            a, b = keys[-1], keys[-2]
            lines.append(comparison(metric, a, b, values[a], values[b]))
            lines.append(
                "Compare shipment counts and mix before inferring a cause. End months may be partial."
            )
            if field == "paid" and values[a] is not None and values[b] is not None and values[a] <= values[b]:
                lines.insert(0, "The latest recorded amount did not increase across these two periods.")
        if q.other:
            lines.append(comparison(metric, q.carrier, q.other, values[q.carrier], values[q.other]))
            for key in keys:
                times = present(buckets[key], "actual_days")
                targets = present(buckets[key], "customer_on_time")
                if times:
                    lines.append(
                        f"{key} averaged {mean(times):.2f} days ({len(times)} timed deliveries). "
                        + (
                            f"{mean(targets):.1%} met requested dates (n={len(targets)})."
                            if targets
                            else "Requested dates unavailable."
                        )
                    )
            lines.append(
                "Compare like routes, weights and deadlines before switching. The shipment mix can differ."
            )
            if metric == "average" and all(buckets.values()):
                lines.append(
                    "Mean packed weights · "
                    + " vs ".join(f"{k} {mean(present(buckets[k], 'weight')):.1f} lb" for k in keys)
                    + "."
                )
        elif group == "carrier" and metric == "reliability":
            lines.append(
                "Historical requested-date rates depend on the mix of routes and deadlines. No carrier guarantee follows."
            )
    else:
        prefix = " · ".join(
            x
            for x in (
                q.carrier,
                q.service,
                q.period and min(dates)[:7] if q.period != "last_year" else str(today.year - 1),
            )
            if x
        )
        lines = [(prefix + " · " if prefix else "") + describe(metric, included)]
    if field == "paid" and included:
        lines.append(
            f"{len(rows)} matching shipments · {len(rows) - len(included)} excluded without payments."
        )
    if included and len(included) < 5:
        lines.append("Small sample. Treat this as descriptive only.")
    if included and metric in ("maximum", "minimum") and not group:
        match = next(row for row in included if row["paid"] == values["All"])
        details.append(
            f"Matching shipment · {match['ship_date']} · {match['carrier']} {match['service']} to {match['destination']}"
        )
    if q.scenario:
        lines.insert(0, scenario(q, rows))
    if group and len(keys) > 6 and group != "month":
        details.append("The reply highlights six groups. The table contains all matching groups.")
    if field == "paid":
        details.append(
            "Per lb uses total payments divided by total paid weight. Group differences use unrounded values."
        )
    if q.metric in ("error", "days", "coverage"):
        details.append(
            "Transit requires valid acceptance and delivery events. Error uses absolute differences in days. Coverage also needs the original interval."
        )
    if q.group == "season":
        lines.append(
            "Calendar seasons describe only the observed months. Compare multiple full years before assuming seasonality."
        )
    return dict(source=source, lines=lines, details=details, table=table, group=group, unit=unit)
