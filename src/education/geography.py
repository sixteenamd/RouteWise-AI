"""Offline Census 2020 ZIP-area state lookup, distinct from USPS address validation."""

import gzip
import json
from functools import lru_cache
from pathlib import Path

FIPS = dict(zip(
    "01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56 60 66 69 72 78".split(),
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY AS GU MP PR VI".split(),
))
REFERENCE = Path(__file__).resolve().parents[2] / "references" / "us_zip_states.json.gz"


@lru_cache(maxsize=1)
def reference():
    with gzip.open(REFERENCE, "rt", encoding="utf-8") as source:
        return json.load(source)


def states_for(zip_code):
    return tuple(reference().get(zip_code, ()))


def resolve_state(zip_code, confirmation=None):
    states = states_for(zip_code)
    if len(states) == 1:
        return states[0]
    if confirmation in (states or FIPS.values()):
        return confirmation
    return None
