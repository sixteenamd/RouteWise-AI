"""Build v1 shipping references from locally downloaded official files.

Usage: PYTHONPATH=. python scripts/build_shipping_reference.py /path/to/downloads
The expected filenames and provenance are documented in PUBLIC_SHIPPING_DATA.md.
"""
import csv
import gzip
import json
import sys
from calendar import monthrange
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

from src.education.geography import FIPS

DATA = Path(sys.argv[1])
OUT = Path(__file__).resolve().parents[1] / "references"
SOURCES = {
    "ga.csv": "https://www.usps.com/business/prices/2026/s-ground-advantage-retail.csv",
    "pm.csv": "https://www.usps.com/business/prices/2026/s-pm-retail.csv",
    "gazetteer": "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2020_Gazetteer/2020_Gaz_zcta_national.zip",
    **{f"noaa{year}": "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
       f"StormEvents_details-ftp_v1.0_d{year}_c20261119.csv.gz" for year in (2022, 2023)},
}
EVENTS = {
    "Snowstorm": {"Blizzard", "Heavy Snow", "Winter Storm", "Lake-Effect Snow", "Ice Storm"},
    "Heavy rain": {"Heavy Rain", "Flash Flood"},
    "Strong winds": {"High Wind", "Strong Wind", "Thunderstorm Wind"},
    "Extreme temperatures": {"Heat", "Excessive Heat", "Cold/Wind Chill", "Extreme Cold/Wind Chill"},
    "Severe regional disruption": {"Hurricane", "Hurricane (Typhoon)", "Tropical Storm", "Tornado"},
}
EVENT_NAMES = {name: scenario for scenario, names in EVENTS.items() for name in names}


def rates(name, ounces):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as handle:
        header, *rows = csv.reader(handle)
    if "9/14/2026" not in header:
        raise ValueError(f"Unexpected rate table revision: {name}")
    units, amounts, fees = ("oz" if ounces else "lb"), {"lb": {}, "oz": {}}, {}
    for row in rows:
        label = row[0] if row else ""
        if label == "Weight Not Over (pounds)":
            units = "lb"
        if label and label[0].isdigit():
            amounts[units][str(Decimal(label).quantize(Decimal("0.001")).normalize())] = [
                int(Decimal(value) * 100) for value in row[1:9]
            ]
        for prefix, kind in (('Nonstandard Length fee > 22', 'length22'),
                             ('Nonstandard Length fee > 30', 'length30'),
                             ('Nonstandard Volume fee', 'volume')):
            if label.startswith(prefix):
                fees[kind] = int(Decimal(next(value for value in row[1:] if value)) * 100)
    if len(amounts["lb"]) != 70 or len(amounts["oz"]) != (4 if ounces else 0) or len(fees) != 3:
        raise ValueError(f"Missing expected USPS prices or fees: {name}")
    return {"amounts_cents": amounts, "fees_cents": fees, "source": SOURCES[name]}


def event_frequency():
    onsets = defaultdict(set)
    counts = {}
    for year in (2022, 2023):
        with gzip.open(DATA / f"noaa{year}", "rt", encoding="latin1", newline="") as handle:
            counts[str(year)] = 0
            for row in csv.DictReader(handle):
                counts[str(year)] += 1
                state = FIPS.get(row["STATE_FIPS"].zfill(2))
                scenario = EVENT_NAMES.get(row["EVENT_TYPE"])
                if state and scenario:
                    stamp = row["BEGIN_YEARMONTH"]
                    onsets[state, int(stamp[4:]), scenario].add((stamp, int(row["BEGIN_DAY"])))
    by_state = defaultdict(lambda: defaultdict(dict))
    for (state, month, scenario), days in sorted(onsets.items()):
        denominator = sum(monthrange(year, month)[1] for year in (2022, 2023))
        by_state[state][month][scenario] = round(len(days) / denominator, 5)
    return by_state, counts


def census_points():
    with ZipFile(DATA / "gazetteer") as archive:
        with archive.open(archive.namelist()[0]) as source:
            points = {}
            for record in csv.DictReader(TextIOWrapper(source, encoding="utf-8"), delimiter="\t"):
                point = {key.strip(): value.strip() for key, value in record.items()}
                points[point["GEOID"]] = [round(float(point[key]), 3) for key in ("INTPTLAT", "INTPTLONG")]
    return points


frequency, counts = event_frequency()
reference = {
    "version": 1, "compiled_on": "2026-12-07", "rate_revision": "2026-09-14",
    "sources": {name: {"url": url, "sha256": sha256((DATA / name).read_bytes()).hexdigest()}
                for name, url in SOURCES.items()},
    "retail": {"GROUND_ADVANTAGE": rates("ga.csv", True), "PRIORITY_MAIL": rates("pm.csv", False)},
    "service_windows": {
        "USPS/GROUND_ADVANTAGE": {"days": [2, 5], "source": "https://www.usps.com/ship/ground-advantage.htm"},
        "USPS/PRIORITY_MAIL": {"days": [2, 3], "source": "https://www.usps.com/ship/priority-mail.htm"},
        "FEDEX/GROUND": {"days": [1, 5], "source": "https://www.fedex.com/en-us/shipping/ground.html"},
        "FEDEX/2DAY": {"days": [2, 2], "source": "https://www.fedex.com/en-us/shipping/2-day-shipping.html"},
    },
    "storm_onset_fraction": frequency, "noaa_record_counts": counts,
}
(OUT / "shipping_v1.json").write_text(json.dumps(reference, indent=2) + "\n")
with (OUT / "us_zcta_points_v1.json.gz").open("wb") as output:
    with gzip.GzipFile(fileobj=output, mode="wb", filename="", mtime=0) as compact:
        compact.write(json.dumps(census_points(), sort_keys=True, separators=(",", ":")).encode())
