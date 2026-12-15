"""Export a compact systematic sample from the approved academic v2 file."""
import argparse
import csv
import gzip
from hashlib import sha256
from pathlib import Path

from scripts.package_academic_submission import ROOT, V2_CONTENT_DIGEST

COLUMNS = ("simulation_year", "split", "origin_region", "destination_region", "carrier", "service",
           "weight_oz", "length_in", "width_in", "height_in", "accepted_at", "promised_at",
           "weather_scenario", "holiday_pressure", "status", "delivered_at", "duration_days",
           "deadline_missed", "price_central_cents", "price_snapshot_date")


def export(source):
    digest = sha256()
    with gzip.open(source, "rb") as stream:
        for part in iter(lambda: stream.read(1 << 20), b""):
            digest.update(part)
    if digest.hexdigest() != V2_CONTENT_DIGEST:
        raise ValueError("Expected the approved academic v2 data.")
    with gzip.open(source, "rt", newline="") as stream:
        rows = [row for i, row in enumerate(csv.DictReader(stream)) if i % 150 == 74]
    with (ROOT / "references/lab_sample.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, COLUMNS, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    export(parser.parse_args().source)
