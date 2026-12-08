"""Tracking boundary and user-reported event handling. No carrier tracking calls."""

import json
import sqlite3
from collections import defaultdict
import re
from datetime import datetime, timezone
from typing import Protocol
from uuid import uuid4

TRACKING_LINKS = {
    "USPS": "https://tools.usps.com/tracking/",
    "UPS": "https://www.ups.com/track",
    "FEDEX": "https://www.fedex.com/en-us/tracking.html",
}
STATUSES = ("Label created", "Accepted", "In transit", "Out for delivery", "Delivered", "Exception", "Unknown")


class TrackingProvider(Protocol):
    def events(self, carrier: str, tracking_number: str) -> tuple[dict, ...]:
        """Return source-attributed, timestamped tracking events for an authorized request."""


class ManualTracking:
    def events(self, carrier, tracking_number):
        return ()


def normalize_number(value):
    number = re.sub(r"[ -]", "", value).upper()
    if not re.fullmatch(r"[A-Z0-9]{10,40}", number):
        raise ValueError("Enter a tracking identifier of 10–40 letters or digits.")
    return number


def detect_carrier(value):
    try:
        number = normalize_number(value)
    except ValueError:
        return None
    if re.fullmatch(r"1Z[A-Z0-9]{16}", number):
        return "UPS"
    if re.fullmatch(r"[A-Z]{2}[0-9]{9}US", number):
        return "USPS"
    return None


def parse_time(value):
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("Enter an ISO timestamp with a UTC offset or Z.")
    return instant.astimezone(timezone.utc)


def manual_event(timestamp, status):
    if status not in STATUSES:
        raise ValueError("Choose a supported tracking status.")
    instant = parse_time(timestamp)
    if instant > datetime.now(timezone.utc):
        raise ValueError("A tracking event may not be in the future.")
    return {"timestamp": instant.isoformat(), "status": status, "source": "User-reported"}


def import_events(text):
    lines = text.strip().splitlines()
    if not lines or len(lines) > 100:
        raise ValueError("Paste 1–100 rows of timestamp and status.")
    events = []
    for line in lines:
        fields = line.split(",")
        if len(fields) != 2:
            raise ValueError("Use one timestamp and status per row, separated by a comma.")
        events.append(manual_event(*(field.strip() for field in fields)))
    return events


def transit_events(events):
    accepted = [event for event in events if event["status"] == "Accepted"]
    delivered = [event for event in events if event["status"] == "Delivered"]
    first_acceptance = min((parse_time(item["timestamp"]) for item in accepted), default=None)
    first_delivery = min((parse_time(item["timestamp"]) for item in delivered), default=None)
    if first_acceptance and first_delivery and first_delivery < first_acceptance:
        return None, None, None
    if first_acceptance is None or first_delivery is None:
        return first_acceptance, first_delivery, None
    return first_acceptance, first_delivery, (first_delivery - first_acceptance).total_seconds() / 86400


TRACKING_SCHEMA = """CREATE TABLE IF NOT EXISTS parcel_tracking (
    owner TEXT NOT NULL, id TEXT NOT NULL, number TEXT NOT NULL, carrier TEXT NOT NULL,
    shipment_id TEXT, PRIMARY KEY (owner, id), UNIQUE (owner, carrier, number)
)"""
EVENT_SCHEMA = """CREATE TABLE IF NOT EXISTS parcel_tracking_event (
    owner TEXT NOT NULL, tracking_id TEXT NOT NULL, timestamp TEXT NOT NULL, status TEXT NOT NULL,
    PRIMARY KEY (owner, tracking_id, timestamp, status)
)"""


def setup_tracking(store):
    store.query(TRACKING_SCHEMA)
    store.query(EVENT_SCHEMA)


def tracking_records(store):
    setup_tracking(store)
    events = defaultdict(list)
    source = "Fictional demo event" if store.demo else "User-reported"
    for identifier, timestamp, status in store.query(
        "SELECT tracking_id, timestamp, status FROM parcel_tracking_event WHERE owner = ? ORDER BY timestamp DESC",
        (store.owner,),
    ):
        events[identifier].append({"timestamp": timestamp, "status": status, "source": source})
    return [
        {"id": identifier, "number": number, "carrier": carrier, "shipment_id": linked, "events": events[identifier]}
        for identifier, number, carrier, linked in store.query(
            "SELECT id, number, carrier, shipment_id FROM parcel_tracking WHERE owner = ? ORDER BY rowid DESC",
            (store.owner,),
        )
    ]


def add_tracking(store, number, carrier, shipment_id=None):
    number = normalize_number(number)
    if store.demo != number.startswith("DEMOSUMMIT"):
        raise ValueError("Use a fictional DEMOSUMMIT identifier in Demo Mode only.")
    if carrier not in TRACKING_LINKS:
        raise ValueError("Confirm the tracking carrier.")
    if shipment_id and not any(row["id"] == shipment_id and row["carrier"] == carrier for row in store.records()):
        raise ValueError("That shipment is unavailable.")
    setup_tracking(store)
    identifier = str(uuid4())
    try:
        store.query("INSERT INTO parcel_tracking VALUES (?, ?, ?, ?, ?)",
                    (store.owner, identifier, number, carrier, shipment_id))
    except sqlite3.IntegrityError:
        raise ValueError("This tracking identifier is already saved.") from None
    return identifier


def append_events(store, identifier, events):
    setup_tracking(store)
    if not store.query("SELECT 1 FROM parcel_tracking WHERE owner=? AND id=?", (store.owner, identifier)):
        raise ValueError("That tracking record is unavailable.")
    normalized = [manual_event(item["timestamp"], item["status"]) for item in events]
    store.query("INSERT OR IGNORE INTO parcel_tracking_event VALUES (?, ?, ?, ?)", [
        (store.owner, identifier, item["timestamp"], item["status"]) for item in normalized
    ], batch=True)

def mark_delivered(store, identifier, local_timestamp):
    """Atomically confirm or correct a user-reported delivery without touching the original estimate."""
    event = manual_event(local_timestamp, "Delivered")
    local = datetime.fromisoformat(local_timestamp.replace("Z", "+00:00"))
    timestamp = event["timestamp"]
    setup_tracking(store)

    def save(connection):
        rows = connection.execute(
            "SELECT shipment_id FROM parcel_tracking WHERE owner=? AND id=?", (store.owner, identifier)
        ).fetchone()
        if rows is None:
            raise ValueError("That tracking record is unavailable.")
        accepted = connection.execute(
            "SELECT min(timestamp) FROM parcel_tracking_event WHERE owner=? AND tracking_id=? AND status='Accepted'",
            (store.owner, identifier),
        ).fetchone()[0]
        if accepted and parse_time(timestamp) < parse_time(accepted):
            raise ValueError("Delivery cannot precede recorded acceptance.")
        shipment_id = rows[0]
        if shipment_id:
            saved = connection.execute(
                "SELECT record FROM shipment_history WHERE owner=? AND id=?", (store.owner, shipment_id),
            ).fetchone()
            if not saved:
                raise ValueError("That shipment is unavailable.")
            record = json.loads(saved[0])
            if local.date().isoformat() < record["shipment"]["shipping_date"]:
                raise ValueError("Delivery cannot precede the shipping date.")
            record.update(actual_delivery=local.date().isoformat(), delivery_local_at=local.isoformat())
            connection.execute("UPDATE shipment_history SET record=? WHERE owner=? AND id=?",
                               (json.dumps(record), store.owner, shipment_id))
        connection.execute(
            "DELETE FROM parcel_tracking_event WHERE owner=? AND tracking_id=? AND status='Delivered'",
            (store.owner, identifier),
        )
        connection.execute("INSERT INTO parcel_tracking_event VALUES (?, ?, ?, 'Delivered')",
                           (store.owner, identifier, timestamp))

    store.transaction(save)
