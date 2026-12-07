"""Build the bundled ZIP-area lookup from Census tab20_zcta520_county20_natl.txt."""
import csv
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

from src.education.geography import FIPS

by_zip = defaultdict(set)
with Path(sys.argv[1]).open(encoding="utf-8-sig", newline="") as source:
    for record in csv.DictReader(source, delimiter="|"):
        zip_code = record["GEOID_ZCTA5_20"]
        state = FIPS.get(record["GEOID_COUNTY_20"][:2])
        if zip_code and state and int(record["AREALAND_PART"] or 0) > 0:
            by_zip[zip_code].add(state)
contents = json.dumps({key: sorted(states) for key, states in sorted(by_zip.items())}, separators=(",", ":"))
Path(sys.argv[2]).write_bytes(gzip.compress(contents.encode(), mtime=0))
