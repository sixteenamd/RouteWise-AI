"""Append seeded customer deadlines to the existing synthetic v2 academic dataset."""

import argparse
import csv
import gzip
import io
import json
import random
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from src.education.deadline import LIKELY, arrival_window, assess_deadline
from src.us_simulation.lab import PUBLIC_MANIFEST_DIGEST, load_public_simulation
from src.us_simulation.simulator import predictions, scenario_features

TZ = {
    "AZ": "America/Phoenix", "CA": "America/Los_Angeles", "CO": "America/Denver", "FL": "America/New_York",
    "GA": "America/New_York", "IL": "America/Chicago", "MA": "America/New_York", "NC": "America/New_York",
    "NY": "America/New_York", "OH": "America/New_York", "TX": "America/Chicago", "WA": "America/Los_Angeles",
}
# Explicit assumptions for academic what-if analysis. Independent of service, weather and outcomes.
WINDOWS = (0, 1, 2, 3, 5, 7, 14)
WEIGHTS = (4, 8, 13, 21, 25, 19, 10)
METHOD = "seeded_hypothetical_customer_v1"
FIELDS = (
    "requested_delivery_date", "requested_delivery_window_days", "requested_deadline_met", "delivery_slack_days",
    "deadline_feasibility", "deadline_generation_method", "deadline_assumed_timezone",
)


def customer_request(identifier, accepted, destination, seed):
    zone = ZoneInfo(TZ[destination])
    shipping_day = accepted.astimezone(zone).date()
    row_seed = sha256(f"{seed}:{identifier}".encode()).digest()
    window = random.Random(row_seed).choices(WINDOWS, WEIGHTS)[0]
    return shipping_day, window, zone


def label_outcome(requested, zone, delivered, observed):
    cutoff = datetime.combine(requested + timedelta(days=1), time.min, zone)
    if delivered:
        return int(delivered < cutoff)
    if observed >= cutoff:
        return 0
    return None


def extend(parent, output, seed):
    prior = json.loads((parent / "manifest.json").read_text())
    original = parent / "generated_shipments.csv.gz"
    digest = sha256(original.read_bytes()).hexdigest()
    if prior.get("pricing_version") != 2 or digest != prior["generated"]["sha256"]:
        raise ValueError("Supply a generated v2 dataset and its matching manifest.")
    models, _ = load_public_simulation()
    x = pd.read_csv(original, parse_dates=["accepted_at", "promised_at", "promise_recorded_at"])
    weather = x.set_index("shipment_id")["weather_scenario"]
    modeled_days = predictions(models["duration"], scenario_features(x, "duration", weather), "duration")
    radius = models["duration"][2]
    label_counts, offset_counts, holdout = Counter(), Counter(), defaultdict(Counter)
    output.mkdir(parents=True, exist_ok=True)
    augmented = output / "generated_shipments.csv.gz"
    sample = output / "synthetic_sample.csv"
    with (gzip.open(original, "rt", newline="") as source,
          augmented.open("wb") as binary,
          gzip.GzipFile(fileobj=binary, filename="", mode="wb", mtime=0) as zipped,
          io.TextIOWrapper(zipped, encoding="utf-8", newline="") as final,
          sample.open("w", newline="", encoding="utf-8") as sample_file):
        rows = csv.reader(source)
        head = next(rows)
        idx = {name: i for i, name in enumerate(head)}
        writer, sample_writer = csv.writer(final, lineterminator="\n"), csv.writer(sample_file, lineterminator="\n")
        writer.writerow(head + list(FIELDS))
        sample_writer.writerow(head + list(FIELDS))
        for index, (row, days) in enumerate(zip(rows, modeled_days, strict=True)):
            identifier, accepted, destination = (row[idx[field]] for field in ("shipment_id", "accepted_at", "destination_region"))
            ship_day, window, zone = customer_request(identifier, datetime.fromisoformat(accepted), destination, seed)
            requested = ship_day + timedelta(days=window)
            feasibility, slack = assess_deadline(arrival_window(ship_day, (max(0, days - radius), days + radius)), requested)
            delivered = row[idx["delivered_at"]]
            observed = datetime.fromisoformat(row[idx["observed_at"]])
            met = label_outcome(requested, zone, datetime.fromisoformat(delivered) if delivered else None, observed)
            label_counts["unknown" if met is None else "met" if met else "missed"] += 1
            offset_counts[window] += 1
            if row[idx["split"]] == "holdout":
                counts = holdout[window]
                counts["rows"] += 1
                if met is not None:
                    counts["known"] += 1
                    counts["met"] += met
                    if feasibility == LIKELY:
                        counts["likely_known"] += 1
                        counts["likely_met"] += met
            values = row + [requested.isoformat(), window, met, slack, feasibility, METHOD, zone.key]
            writer.writerow(values)
            if index < 30:
                sample_writer.writerow(values)
    if sum(label_counts.values()) != prior["generated"]["rows"]:
        raise ValueError("Unexpected v2 shipment count.")
    manifest = prior | {"dataset_version": 3, "generated": prior["generated"] | {
        "sha256": sha256(augmented.read_bytes()).hexdigest(),
    }, "customer_deadlines": {
        "parent_dataset_sha256": digest, "model_manifest_sha256": PUBLIC_MANIFEST_DIGEST, "seed": seed,
        "method": METHOD, "calendar_day_offsets": dict(zip(WINDOWS, WEIGHTS)), "offset_counts": dict(sorted(offset_counts.items())),
        "outcomes": dict(label_counts), "holdout_by_requested_window": {key: dict(holdout[key]) for key in sorted(holdout)},
        "destination_timezone": "State-capital proxy. May differ from the actual ZCTA time zone.",
        "sample_sha256": sha256(sample.read_bytes()).hexdigest(),
    }}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Directory containing the generated v2 dataset.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=271828)
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve():
        parser.error("--output must be different from --input.")
    extend(args.input, args.output, args.seed)


if __name__ == "__main__":
    main()
