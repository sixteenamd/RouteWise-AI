"""Generate and isolate the fictional Summit Goods Co. presentation records."""

import json
import random
from datetime import date, datetime, time, timedelta, timezone
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import pandas as pd

from src.education.deadline import arrival_window
from src.education.history import History
from src.education.precision_pricing import precise_estimate
from src.education.prediction import SOURCE, proxy_date
from src.education.public_data import REFERENCES
from src.us_simulation.lab import PUBLIC_MANIFEST_DIGEST, load_public_simulation
from src.us_simulation.simulator import SERVICE_DAYS, predictions, scenario, scenario_features

PROFILE = "Summit Goods Co."
AS_OF = date(2026, 12, 8)
SEED = 261210
DEMO_FILE = REFERENCES / "summit_goods_demo.json"
LANES = [("80202", "CO"), ("90012", "CA"), ("98101", "WA"), ("85004", "AZ"),
         ("60601", "IL"), ("10001", "NY"), ("30303", "GA"), ("73301", "TX"),
         ("33101", "FL"), ("02108", "MA"), ("28202", "NC"), ("43215", "OH")]
ZONES = {"AZ": "America/Phoenix", "CA": "America/Los_Angeles", "CO": "America/Denver",
         "FL": "America/New_York", "GA": "America/New_York", "IL": "America/Chicago",
         "MA": "America/New_York", "NC": "America/New_York", "NY": "America/New_York",
         "OH": "America/New_York", "TX": "America/Chicago", "WA": "America/Los_Angeles"}
DRAFT_KEYS = {"shipment", "carrier_quotes", "guaranteed_only", "active_tracking_id", "delivery_section"}
DRAFT_PREFIXES = ("education_", "rw_", "quote_", "guidance_")


def generate_demo():
    rng = random.Random(SEED)
    records, tracking, inputs = [], [], []
    services = list(SERVICE_DAYS)
    months = [date(2026, month, 1) for month in range(6, 12)]
    shipping_days = [start + timedelta(days=rng.randrange(28)) for start in months for _ in range(40)]
    shipping_days += [AS_OF - timedelta(days=age) for age in (4, 4, 3, 3, 2, 2, 1, 0)]
    for index, ship in enumerate(shipping_days):
        carrier, service = rng.choices(services, (33, 15, 22, 8, 16, 6))[0]
        postal, state = LANES[0] if index % 5 == 0 else rng.choice(LANES)
        similar = postal == "80202"
        weight = round(rng.uniform(6.8, 9.6) if similar else rng.triangular(.5, 19.8, 2.0), 1)
        dimensions = [14, 10, 8] if similar else list(rng.choice(((9, 6, 4), (13, 10, 6), (17, 13, 10), (22, 18, 15))))
        deadline = ship + timedelta(days=rng.choice((3, 4, 5, 7, 10)))
        weather = rng.choices(("Clear", "Heavy rain", "Strong winds", "Snowstorm"), (78, 10, 8, 4))[0]
        shipment = {
            "mode": "Business", "priority": "Balanced", "shipping_date": ship.isoformat(),
            "deliver_by": deadline.isoformat(), "origin_zip": "90210", "destination_zip": postal,
            "weight": weight, **dict(zip(("length", "width", "height"), dimensions)),
        }
        estimates = precise_estimate(shipment | {"shipping_date": date(2026, 12, 10)}, carrier, service) or {}
        cents = estimates.get("central_cents")
        estimate = round(cents / 100 if cents is not None else 8.75 + .63 * weight + 5 * (service not in ("GROUND", "GROUND_ADVANTAGE")), 2)
        row_id = str(uuid5(NAMESPACE_URL, f"routewise-fictional-summit-v1-{index}"))
        records.append({
            "id": row_id, "demo": True, "shipment": shipment, "origin_state": "CA", "destination_state": state,
            "carrier": carrier, "service": service, "weather": weather, "source": SOURCE, "model": PUBLIC_MANIFEST_DIGEST,
            "original_price_estimate": {"amount": estimate, "basis": "Fictional demo estimate"},
            "price": round(estimate * rng.uniform(.78, 1.20), 2) if index < 246 else None,
            "price_basis": "User-recorded payment" if index < 246 else "User-entered quote",
        })
        inputs.append(scenario(carrier, service, "CA", state, proxy_date(ship, carrier),
                               weight * 16, dimensions, public_profile=True))
        tracking.append({"shipment_id": row_id, "number": f"DEMOSUMMIT{index + 1:04d}", "carrier": carrier, "events": []})

    models, _ = load_public_simulation()
    features = pd.DataFrame(inputs)
    weather = pd.Series([row["weather"] for row in records])
    durations = predictions(models["duration"], scenario_features(features, "duration", weather), "duration")
    risks = predictions(models["delay"], scenario_features(features, "delay", weather), "delay")
    radius = models["duration"][2]
    for index, (record, parcel, ship, days, risk) in enumerate(zip(records, tracking, shipping_days, durations, risks)):
        interval = [max(0, float(days) - radius), float(days) + radius]
        record.update(duration=float(days), delay_risk=float(risk), original_duration_interval=interval,
                      modeled_arrival_window=arrival_window(ship, interval))
        if index >= 246:  # Two label-only December shipments.
            continue
        # Daytime acceptance scans and destination-local outcome dates for the fictional lanes.
        accepted = datetime.combine(ship, time(17), timezone.utc)
        events = parcel["events"]
        events.append({"timestamp": accepted.isoformat(), "status": "Accepted"})
        if index >= 240:
            events.append({"timestamp": (accepted + timedelta(hours=9)).isoformat(), "status": "In transit"})
            continue
        hours = max(22, round(24 * (days + rng.gauss(.22, 1.16) + (1.7 if index % 15 == 0 else 0))))
        delivered = accepted + timedelta(hours=hours)
        events.extend({"timestamp": timestamp.isoformat(), "status": status} for timestamp, status in (
            (accepted + timedelta(hours=10), "In transit"),
            (delivered - timedelta(hours=3), "Out for delivery"), (delivered, "Delivered"),
        ))
        local = delivered.astimezone(ZoneInfo(ZONES[record["destination_state"]]))
        record["actual_delivery"] = local.date().isoformat()
        record["delivery_local_at"] = local.isoformat()
    return {"version": 1, "profile": PROFILE, "as_of": AS_OF.isoformat(), "seed": SEED,
            "shipments": records, "tracking": tracking}


def new_demo_history(owner):
    from src.education.tracking import add_tracking, append_events

    data = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    store = History(owner, demo=True)
    store.import_json(json.dumps(data).encode())
    for parcel in data["tracking"]:
        key = add_tracking(store, parcel["number"], parcel["carrier"], parcel["shipment_id"])
        append_events(store, key, parcel["events"])
    return store


def shipment_context(state):
    return {key: state[key] for key in state if key in DRAFT_KEYS or (
        key.startswith(DRAFT_PREFIXES) and key != "education_ephemeral_history"
    )}


def change_demo(state, action, owner):
    if action == "exit":
        ordinary = state.pop("summit_ordinary_context")
        for key in shipment_context(state):
            del state[key]
        state.update(ordinary)
        state.pop("summit_history")
    else:
        demo = new_demo_history(owner)
        if action == "load":
            state["summit_ordinary_context"] = shipment_context(state)
        for key in shipment_context(state):
            del state[key]
        state["summit_history"] = demo
