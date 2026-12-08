"""Per-viewer parcel decision history backed by SQLite."""

import json
import math
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
from uuid import UUID, uuid4

from src.education.deadline import UNKNOWN, assess_deadline
from src.education.prediction import SOURCE
from src.education.tracking import parse_time
from src.us_simulation.simulator import LOCATIONS, SERVICE_DAYS, WEATHER
from src.validation import SHIPPING_MODES, SHIPPING_PRIORITIES, validate_shipment

SCHEMA = """CREATE TABLE IF NOT EXISTS shipment_history (
    owner TEXT NOT NULL, id TEXT NOT NULL, shipping_date TEXT NOT NULL, record TEXT NOT NULL,
    PRIMARY KEY (owner, id)
)"""


def number(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError("Invalid history record or unsupported numerical value.")
    return value


def day(value):
    return date.fromisoformat(value).isoformat()


def clean_record(row, *, demo=False):
    """Copy only supported fields and enforce a versioned interpretation on import."""
    try:
        if row.get("demo") is True and not demo:
            raise ValueError("Fictional records belong to Demo Mode.")
        shipment = row["shipment"]
        origin, destination = row["origin_state"], row["destination_state"]
        carrier, service = row["carrier"], row["service"]
        if origin not in LOCATIONS or destination not in LOCATIONS or (carrier, service) not in SERVICE_DAYS:
            raise ValueError
        if row["weather"] not in WEATHER or row["source"] != SOURCE:
            raise ValueError
        if shipment["mode"] not in SHIPPING_MODES or shipment["priority"] not in SHIPPING_PRIORITIES:
            raise ValueError
        normalized = {field: shipment[field] for field in ("mode", "priority", "origin_zip", "destination_zip")}
        normalized["shipping_date"] = date.fromisoformat(shipment["shipping_date"])
        requested = date.fromisoformat(shipment["deliver_by"]) if shipment.get("deliver_by") else None
        if requested is not None:
            normalized["deliver_by"] = requested
        for field in ("weight", "length", "width", "height"):
            normalized[field] = number(shipment[field], 0.001, 1000)
        if validate_shipment(normalized, today=date.min):
            raise ValueError
        normalized["shipping_date"] = normalized["shipping_date"].isoformat()
        arrival = row.get("modeled_arrival_window")
        if arrival is not None:
            if not isinstance(arrival, (list, tuple)) or len(arrival) != 2:
                raise ValueError
            if assess_deadline(arrival, requested or date.max)[0] == UNKNOWN or day(arrival[0]) < normalized["shipping_date"]:
                raise ValueError
            arrival = [day(value) for value in arrival]
        if requested:
            normalized["deliver_by"] = requested.isoformat()
        estimate = row.get("original_price_estimate")
        if estimate is not None:
            if not isinstance(estimate, dict) or estimate.get("basis") not in (
                "User-entered quote", "Educational price estimate", "Fictional demo estimate",
            ) or (estimate["basis"] == "Fictional demo estimate" and not demo):
                raise ValueError
            estimate = {"amount": number(estimate["amount"], 0, 100_000), "basis": estimate["basis"]}
        interval = row.get("original_duration_interval")
        if interval is not None:
            lower, upper = interval
            if not number(lower, 0, 100) <= row["duration"] <= number(upper, 0, 100):
                raise ValueError
            interval = [lower, upper]
        model = row["model"]
        if not isinstance(model, str) or len(model) != 64 or any(ch not in "0123456789abcdef" for ch in model):
            raise ValueError
        actual = day(row["actual_delivery"]) if row.get("actual_delivery") else None
        if actual and actual < normalized["shipping_date"]:
            raise ValueError
        local_value = row.get("delivery_local_at")
        local = datetime.fromisoformat(local_value.replace("Z", "+00:00")) if local_value else None
        if local and (local.utcoffset() is None or local.date().isoformat() != actual):
            raise ValueError
        promise = parse_time(row["commitment_at"]) if row.get("commitment_at") else None
        if promise and promise.date() < date.fromisoformat(normalized["shipping_date"]):
            raise ValueError
        basis = row.get("price_basis", "User-entered quote")
        if basis not in ("User-entered quote", "User-recorded payment"):
            raise ValueError
        return {
            "id": str(UUID(row["id"])), "shipment": normalized,
            "origin_state": origin, "destination_state": destination,
            "carrier": carrier, "service": service, "weather": row["weather"],
            "duration": number(row["duration"], 0, 100),
            "delay_risk": number(row["delay_risk"], 0, 1),
            "price": number(row["price"], 0, 100_000) if row.get("price") is not None else None,
            "price_basis": basis, "actual_delivery": actual, "model": model, "source": SOURCE,
            "commitment_at": promise.isoformat() if promise else None,
            **({"modeled_arrival_window": arrival} if arrival else {}),
            **({"original_price_estimate": estimate} if estimate is not None else {}),
            **({"original_duration_interval": interval} if interval else {}),
            **({"delivery_local_at": local.isoformat()} if local else {}),
            **({"demo": True} if demo else {}),
        }
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        raise ValueError("Invalid shipment history record.") from None


class History:
    def __init__(self, owner, path=None, *, demo=False):
        if demo and path:
            raise ValueError("Demo history must use isolated session storage.")
        self.owner = owner
        self.demo = demo
        self.path = Path(path) if path else None
        self.memory = sqlite3.connect(":memory:", check_same_thread=False) if not path else None

    def transaction(self, operation):
        def execute(connection):
            with connection:
                connection.execute(SCHEMA)
                return operation(connection)
        if self.memory is not None:
            return execute(self.memory)
        try:
            descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(descriptor)
        with closing(sqlite3.connect(self.path)) as connection:
            return execute(connection)

    def query(self, sql, values=(), *, batch=False):
        def run(connection):
            cursor = connection.executemany(sql, values) if batch else connection.execute(sql, values)
            return cursor.fetchall()
        return self.transaction(run)

    def records(self):
        return [
            json.loads(payload)
            for (payload,) in self.query(
                "SELECT record FROM shipment_history WHERE owner = ? ORDER BY shipping_date DESC, rowid DESC",
                (self.owner,),
            )
        ]

    def save(self, record):
        row = clean_record(dict(record, id=record.get("id") or str(uuid4())), demo=self.demo)
        self.query(
            """INSERT INTO shipment_history VALUES (?, ?, ?, ?)
               ON CONFLICT(owner, id) DO UPDATE SET record=excluded.record, shipping_date=excluded.shipping_date""",
            (self.owner, row["id"], row["shipment"]["shipping_date"], json.dumps(row)),
        )

        return row["id"]

    def import_json(self, data):
        if len(data) > 1_000_000:
            raise ValueError("Use a history export smaller than 1 MB.")
        try:
            document = json.loads(data)
            if document["version"] != 1 or not 0 <= len(document["shipments"]) <= 500:
                raise ValueError
            records = [clean_record(row, demo=self.demo) for row in document["shipments"]]
        except (KeyError, TypeError, ValueError, UnicodeError):
            raise ValueError("Invalid RouteWise history export.") from None
        self.query(
            "INSERT OR IGNORE INTO shipment_history VALUES (?, ?, ?, ?)",
            [(self.owner, row["id"], row["shipment"]["shipping_date"], json.dumps(row)) for row in records],
            batch=True,
        )

    def export_json(self):
        return json.dumps({"version": 1, "shipments": self.records()}, indent=2)


def search(records, term):
    term = term.casefold().strip()
    return [row for row in records if any(term in value.casefold() for value in (
        row["carrier"], row["service"], row["origin_state"], row["destination_state"],
        row["shipment"]["origin_zip"], row["shipment"]["destination_zip"], row["shipment"]["shipping_date"],
    ))]


def similar(records, shipment):
    def distance(row):
        previous = row["shipment"]
        weight = abs(previous["weight"] - shipment["weight"]) / max(shipment["weight"], 0.001)
        axes = sorted(shipment[axis] for axis in ("length", "width", "height"))
        past = sorted(previous[axis] for axis in ("length", "width", "height"))
        return weight + sum(abs(a - b) / max(a, 0.001) for a, b in zip(axes, past))
    return sorted(records, key=distance)[:3] if shipment else []
