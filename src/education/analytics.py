"""Derive shipment facts only from evidence recorded by the viewer."""

from src.education.tracking import parse_time, transit_events


def shipment_facts(record, tracking):
    matches = [item for item in tracking if item["shipment_id"] == record["id"]
               and item["carrier"] == record["carrier"]]
    timelines = {transit_events(item["events"]) for item in matches} - {(None, None, None)}
    accepted, delivery, days = timelines.pop() if len(timelines) == 1 else (None, None, None)
    on_time = None
    reported_day = record.get("actual_delivery")
    if reported_day and delivery and reported_day != delivery.date().isoformat():
        delivery, days = None, None
    promise = parse_time(record["commitment_at"]) if record.get("commitment_at") else None
    if delivery and promise and (accepted is None or promise >= accepted):
        on_time = delivery <= promise
    paid = record["price"] if record["price_basis"] == "User-recorded payment" else None
    return {"completed": bool(reported_day or delivery), "actual_days": days, "on_time": on_time,
            "paid": paid, "carrier": record["carrier"], "service": record["service"],
            "modeled_days": record["duration"], "month": record["shipment"]["shipping_date"][:7]}
