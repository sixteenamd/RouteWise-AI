"""Rebuild the route map's reviewed facility snapshot from pinned public records."""

import argparse
from collections import defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

from src.education.carrier_routes import ROLES, mainland, miles_between
from src.education.public_data import REFERENCES

SOURCE_DIR = REFERENCES / "carrier_route_sources"
RETRIEVED = "2026-12-09"
CENSUS = "https://geocoding.geo.census.gov/geocoder/"
POSTAL = "https://postalpro.usps.com/service-hubs-and-facilities/facilityfile"
EPA = "https://echo.epa.gov/detailed-facility-report?fid="
CARRIERS = ("USPS", "UPS", "FEDEX")
EXCLUDED_EPA_IDS = {
    "110070095712",  # Oakland Hub label on a Quincy permit, not a reliable hub location.
    "110065294103",  # EPA point conflicts with the published LA address; a separate exact record resolves it.
}
POSTAL_ROLES = {
    "Processing and Distribution Center/Facility (PDC/PDF)": "regional sorting hub",
    "Processing and Distribution Center (PDC)": "regional sorting hub",
    "Network Distribution Center (NDC/ASF)": "national distribution hub",
    "Airport Mail Center or Facility": "air gateway",
    "Air Transfer Center (ATC)": "air gateway",
}


def fingerprint(value):
    value = value.upper()
    expansions = {"NORTH": "N", "EAST": "E", "SOUTH": "S", "WEST": "W", "STREET": "ST",
                  "AVENUE": "AVE", "ROAD": "RD", "WAY": "WY", "DRIVE": "DR", "HIGHWAY": "HWY",
                  "PARKWAY": "PKWY", "BOULEVARD": "BLVD", "PLACE": "PL"}
    return tuple(expansions.get(word, word) for word in re.findall(r"[A-Z0-9]+", value))


def point_from_values(lon, lat):
    try:
        point = (float(lon), float(lat))
    except (ValueError, TypeError):
        return None
    return point if mainland(point) else None


def placement(row, postal):
    if row["geocode_status"] in ("Exact", "Non_Exact"):
        location = row["geocode_address"].rsplit(", ", 3)
        lon, lat = row["geocode_point"].split(",")
        point = point_from_values(lon, lat)
        if (len(location) == 4 and location[2] == row["state"]
                and fingerprint(location[1]) == fingerprint(row["city"]) and point):
            # Certain government records use USPS's facility-specific mailing ZIP.
            # Coordinate evidence is for the street, not the facility mail ZIP.
            if row["geocode_status"] == "Exact":
                return point, CENSUS
            if not postal and (location[-1] == row["zip"]
                               and fingerprint(location[0]) == fingerprint(row["street"])):
                return point, CENSUS
            if row["id"] == "110071777232" and location[-1] == row["zip"]:
                # EPA's alias is WORLD WEST WAY. Census resolves 7401 WORLD WAY W at LAX.
                return point, CENSUS
    if not postal and row["accuracy"].isdigit() and 0 < int(row["accuracy"]) <= 150:
        point = point_from_values(row["lon"], row["lat"])
        if point:
            return point, "https://www.epa.gov/frs"
    return None, None


def record(row, source_kind):
    postal = source_kind == "postal"
    role = POSTAL_ROLES.get(row.get("type")) if postal else row.get("role")
    if (role not in ROLES or (not postal and row["id"] in EXCLUDED_EPA_IDS) or not re.match(r"^\d+ ", row["street"])
            or postal and re.search(r"MATHESON|FEDEX|UNITED PARCEL", row["name"])):
        return None
    point, coordinate_source = placement(row, postal)
    if point is None:
        return None
    carrier = "USPS" if postal else row["carrier"]
    if carrier not in CARRIERS or not re.fullmatch(r"[0-9]{5}", row["zip"]):
        return None
    return {
        "id": f"{source_kind}-{row['id']}",
        "carrier": carrier, "name": row["name"], "facility_type": row.get("type", role),
        "role": role, "street_address": row["street"], "city": row["city"], "state": row["state"],
        "zip": row["zip"], "coordinates": [round(value, 6) for value in point],
        "ground": True, "air": role == "air gateway",
        "operational_status": "unverified",
        "verification_status": "documented role and approximate mapped address",
        "source_name": "USPS PostalPro Facility File" if postal else "U.S. EPA ECHO/FRS",
        "source_url": POSTAL if postal else EPA + row["id"],
        "source_publication_date": "2019-03-07" if postal else None,
        "retrieved_date": RETRIEVED, "coordinate_source_url": coordinate_source,
    }


def deduplicate(records):
    accepted = []
    places = defaultdict(list)
    ids = set()
    for row in records:
        place = (row["carrier"], row["state"])
        candidates = places[place]
        street = fingerprint(row["street_address"])
        name = fingerprint(row["name"])
        if row["id"] in ids or any(
            miles_between(row["coordinates"], other["coordinates"]) <= .28
            or (fingerprint(other["city"]) == fingerprint(row["city"])
                and (fingerprint(other["street_address"]) == street
                     or fingerprint(other["name"]) == name and other["zip"] == row["zip"]))
            for other in candidates
        ):
            continue
        candidates.append(row)
        ids.add(row["id"])
        accepted.append(row)
    return accepted


def build(source_dir=SOURCE_DIR):
    rows = []
    checksums = {}
    for kind in ("epa", "postal"):
        path = source_dir / f"{kind}_20261209.csv"
        checksums[path.name] = sha256(path.read_bytes()).hexdigest()
        with path.open(encoding="utf-8", newline="") as source:
            rows.extend(row for source_row in csv.DictReader(source) if (row := record(source_row, kind)))
    # Prefer more recent ECHO locators over archived directory duplicates and exact Census matches
    # over coordinates without address-range corroboration.
    rows.sort(key=lambda row: (row["id"].startswith("postal-"),
                               row["coordinate_source_url"] != CENSUS, row["id"]))
    rows = sorted(deduplicate(rows), key=lambda row: (row["carrier"], row["state"], row["name"], row["id"]))
    coverage = {}
    for carrier in CARRIERS:
        subset = [row for row in rows if row["carrier"] == carrier]
        coverage[carrier] = {"count": len(subset), "jurisdictions": sorted({row["state"] for row in subset}),
                             "air_gateways": sum(row["air"] for row in subset)}
    return {"schema_version": 1, "input_sha256": checksums, "coverage": coverage, "facilities": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=REFERENCES / "carrier_route_facilities_v1.json")
    args = parser.parse_args()
    args.output.write_text(json.dumps(build(), indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
