"""Derive shipping performance from recorded evidence and preserve its coverage."""

from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from statistics import mean

from src.education.tracking import parse_time, transit_events


def shipment_facts(record, tracking):
    matches = [item for item in tracking if item["shipment_id"] == record.get("id")
               and item["carrier"] == record["carrier"]]
    timelines = {transit_events(item["events"]) for item in matches} - {(None, None, None)}
    accepted, delivery, days = timelines.pop() if len(timelines) == 1 else (None, None, None)
    reported_day = record.get("actual_delivery")
    local_stamp = record.get("delivery_local_at")
    if delivery and ((local_stamp and parse_time(local_stamp) != delivery) or
                     (reported_day and not local_stamp and reported_day != delivery.date().isoformat())):
        delivery, days = None, None
    ship = record["shipment"]
    if accepted and accepted.date().isoformat() < ship["shipping_date"]:
        accepted, delivery, days = None, None, None
    promise = parse_time(record["commitment_at"]) if record.get("commitment_at") else None
    on_time = delivery <= promise if delivery and promise and (accepted is None or promise >= accepted) else None
    paid = record["price"] if record["price_basis"] == "User-recorded payment" else None
    estimate = (record.get("original_price_estimate") or {}).get("amount")
    completed = bool(reported_day or delivery)
    events = [event for item in matches for event in item["events"]]
    last = max(events, key=lambda event: parse_time(event["timestamp"]), default=None)
    stage = "Delivered" if completed else last["status"] if last else "Planned"
    interval = record.get("original_duration_interval")
    signed = days - record["duration"] if days is not None else None
    wanted = ship.get("deliver_by")
    return {
        "id": record.get("id"), "completed": completed,
        "active": stage in ("Accepted", "In transit", "Out for delivery", "Exception"), "stage": stage,
        "actual_days": days, "on_time": on_time, "customer_on_time": reported_day <= wanted if reported_day and wanted else None,
        "estimated": estimate, "paid": paid, "price_difference": paid - estimate if estimate is not None and paid is not None else None,
        "carrier": record["carrier"], "service": record["service"], "modeled_days": record["duration"],
        "month": ship["shipping_date"][:7], "ship_date": ship["shipping_date"], "destination": record.get("destination_state"),
        "signed_error": signed, "absolute_error": abs(signed) if signed is not None else None,
        "interval_covered": interval[0] <= days <= interval[1] if days is not None and interval else None,
        "acceptance": accepted, "delivery": delivery,
    }


def history_facts(records, tracking):
    grouped = defaultdict(list)
    for item in tracking:
        grouped[item["shipment_id"]].append(item)
    return [shipment_facts(row, grouped[row["id"]]) for row in records]


def present(rows, name):
    return [row[name] for row in rows if row[name] is not None]


def history_insights(records, facts):
    if not facts:
        return []
    favorite, count = Counter(row["carrier"] for row in facts).most_common(1)[0]
    notes = [f"{favorite} was the most-used carrier with {count} of {len(facts)} selected shipments."]
    by_destination = defaultdict(list)
    for fact in facts:
        if fact["paid"] is not None and fact["destination"]:
            by_destination[fact["destination"]].append(fact["paid"])
    priced = [(state, payments) for state, payments in by_destination.items() if len(payments) >= 3]
    if priced:
        state, payments = max(priced, key=lambda pair: mean(pair[1]))
        notes.append(f"{state} had the highest mean recorded cost among destinations with at least three payments: "
                     f"${mean(payments):.2f} across {len(payments)} shipments.")
    groups = defaultdict(list)
    for row, fact in zip(records, facts):
        ship = row["shipment"]
        deadline = ship.get("deliver_by")
        days = (date.fromisoformat(deadline) - date.fromisoformat(ship["shipping_date"])).days if deadline else None
        key = (ship["origin_zip"], ship["destination_zip"], round(ship["weight"] / 2),
               tuple(round(ship[axis] / 2) for axis in ("length", "width", "height")))
        if days is not None and days >= 5 and all(fact[k] is not None for k in ("paid", "actual_days", "customer_on_time")):
            groups[key].append(fact)
    alternative = None
    for lane, group in sorted(groups.items(), key=lambda entry: -len(entry[1])):
        ground = [row for row in group if row["service"] in ("GROUND", "GROUND_ADVANTAGE")]
        express = [row for row in group if row not in ground]
        if min(len(ground), len(express)) < 3:
            continue
        ground_cost, express_cost = (mean(present(rows, "paid")) for rows in (ground, express))
        rates = [mean(present(rows, "customer_on_time")) for rows in (ground, express)]
        if ground_cost < express_cost and rates[0] < rates[1] and alternative is None:
            alternative = (f"For flexible {lane[0]} → {lane[1]} parcels of similar size, ground averaged "
                           f"${ground_cost:.2f} with {rates[0]:.0%} on time ({len(ground)} records). Expedited averaged "
                           f"${express_cost:.2f} with {rates[1]:.0%} on time ({len(express)} records). "
                           "Use the modeled deadline comparison before changing service.")
        if ground_cost < express_cost and rates[0] >= rates[1]:
            notes.append(f"Review ground for flexible {lane[0]} → {lane[1]} shipments. Comparable parcels with "
                         f"at least five calendar days averaged ${ground_cost:.2f} on ground ({len(ground)}, "
                         f"{rates[0]:.0%} met the deadline) and ${express_cost:.2f} on expedited ({len(express)}, "
                         f"{rates[1]:.0%}). These historical comparisons do not establish future savings.")
            break
    else:
        notes.append(alternative or "No matched ground and expedited group supports a cost-saving recommendation with its recorded deadline outcomes.")
    return notes


def observed_export(store, records, facts, *, permitted):
    if store.demo or not permitted:
        return []
    output = []
    export_time = datetime.now(timezone.utc).isoformat()
    for row, fact in zip(records, facts):
        if row.get("demo") or fact["actual_days"] is None or fact["actual_days"] <= 0:
            continue
        ship = row["shipment"]
        output.append({
            "shipment_id": row["id"], "origin_country": "US", "destination_country": "US",
            "origin_region": row["origin_state"], "destination_region": row["destination_state"],
            "carrier": row["carrier"], "service": row["service"], "status": "delivered",
            "accepted_at": fact["acceptance"].isoformat(), "delivered_at": fact["delivery"].isoformat(),
            "observed_at": export_time, "weight_oz": ship["weight"] * 16,
            **{f"{axis}_in": ship[axis] for axis in ("length", "width", "height")},
        })
    return output
