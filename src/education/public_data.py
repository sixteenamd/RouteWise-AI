"""Pinned public inputs used in the educational dashboard and simulator."""
import gzip
import json
from functools import lru_cache
from pathlib import Path

REFERENCES = Path(__file__).resolve().parents[2] / "references"


@lru_cache(maxsize=1)
def shipping_reference():
    data = json.loads((REFERENCES / "shipping_v1.json").read_text())
    if data["version"] != 1:
        raise ValueError("Unsupported shipping reference version.")
    return data


@lru_cache(maxsize=1)
def census_points():
    with gzip.open(REFERENCES / "us_zcta_points_v1.json.gz", "rt", encoding="utf-8") as source:
        return json.load(source)
