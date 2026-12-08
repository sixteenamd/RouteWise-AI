"""Extract numeric U.S. retail tariff cells from pinned public carrier documents."""
import argparse
import json
import re
import subprocess
from decimal import Decimal
from hashlib import sha256
from math import ceil
from pathlib import Path

UPS = "https://assets.ups.com/assets/resources/webcontent/en_US/retail_rates.pdf"
FEDEX = ("https://www.fedex.com/content/dam/fedex/us-united-states/services/"
         "FedEx_Retail_Rates_2026.xlsx")
DIGESTS = {
    "ups.pdf": "0e2d8f737d0a4ce56e077efe3da5ea4d25b3ea85f88b42021ee1d0374d330da2",
    "fedex-2027.xlsx": "1c89febadf69c929d20efc1776250922c953d25faa51f4a294b18dbd717c0d08",
    "fedex.xlsx": "ccd3db15aeab97508948ebfe1f0b4b0588d6ae587d23df4f67b7b6173be985da",
}
BANDS = ((1, 2), (3, 5), (6, 10), (11, 20), (21, 35), (36, 50), (51, 70))
ROOT = Path(__file__).resolve().parents[1]


def cents(value):
    return int(Decimal(str(value)) * 100)


def ups_amounts(path, first_page, last_page):
    extract = subprocess.check_output(
        ["pdftotext", "-layout", "-f", str(first_page), "-l", str(last_page), str(path), "-"], text=True,
    )
    result = {}
    row_pattern = r"^\s*(\d+)(?:\s+Lbs?\.)?\s{2,}((?:\$?\d[\d,]*\.\d{2}\s*){10})$"
    for line in extract.splitlines():
        match = re.fullmatch(row_pattern, line.replace("\x07", ""))
        if match:
            weight, values = match.groups()
            if weight in result:
                raise ValueError("Duplicate UPS weight row")
            result[weight] = [cents(value.replace(",", "")) for value in re.findall(r"[\d,]+\.\d{2}", values)[:7]]
    validate_rows(result, 150)
    return result


def fedex_amounts(sheet, header):
    rows = iter(sheet.values)
    for row in rows:
        if row[0] == header:
            break
    else:
        raise ValueError(f"Missing FedEx section: {header}")
    zone = next(row for row in rows if row[0] == "Zones")
    if zone[0] != "Zones" or tuple(zone[1:8]) != tuple(range(2, 9)):
        raise ValueError("Unexpected FedEx zone columns")
    result = {}
    for row in rows:
        weight = row[0]
        if weight in ("1 lb.", "2 lbs."):
            weight = int(weight.split()[0])
        if not isinstance(weight, int):
            continue
        if not 1 <= weight <= 150 or str(weight) in result:
            raise ValueError(f"Unexpected FedEx weight {weight}")
        result[str(weight)] = [cents(value) for value in row[1:8]]
        if weight == 150:
            break
    validate_rows(result, 150)
    return result


def validate_rows(rows, maximum):
    if set(rows) != {str(n) for n in range(1, maximum + 1)}:
        raise ValueError(f"Expected exactly {maximum} weight rows; found {len(rows)}")
    if any(len(row) != 7 or min(row) <= 0 for row in rows.values()):
        raise ValueError("Expected seven positive zone prices per weight")


def summarize(rows):
    # Export coarse dollar ranges only. The guides and individual cells stay local.
    groups = ((2, 4), (5, 6), (7, 8))
    profile = {}
    for first, last in BANDS:
        profile[str(last)] = []
        for low_zone, high_zone in groups:
            cells = [rows[str(weight)][zone - 2]
                     for weight in range(first, last + 1) for zone in range(low_zone, high_zone + 1)]
            profile[str(last)].append([min(cells) // 500 * 500, ceil(max(cells) / 500) * 500])
    return profile


def sourced_rates(directory):
    import openpyxl  # Only the offline extraction needs the workbook reader.

    for name, expected in DIGESTS.items():
        if sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Source digest changed: {name}. Review the new source and tariff before updating.")
    result = {
        "version": 1,
        "UPS": {
            "carrier": "UPS", "source": UPS, "sha256": DIGESTS["ups.pdf"], "revision": "2024-12-23",
            "edition": "2025", "retail_divisor": 166,
            "services": {"GROUND": ups_amounts(directory / "ups.pdf", 86, 89),
                         "2ND_DAY_AIR": ups_amounts(directory / "ups.pdf", 76, 79)},
        },
    }
    for year, name, revision, effective, coverage_end in (
        (2026, "fedex.xlsx", "2026-04-20", "2026-01-05", "2027-01-04"),
        (2027, "fedex-2027.xlsx", "2027-01-04", "2027-01-04", "2028-01-01"),
    ):
        workbook = openpyxl.load_workbook(directory / name, data_only=True, read_only=True)
        result[f"FEDEX_{year}"] = {
            "carrier": "FEDEX", "source": FEDEX.replace("2026", str(year)), "sha256": DIGESTS[name],
            "effective": effective, "revision": revision, "coverage_end": coverage_end, "retail_divisor": 139,
            "services": {
                "GROUND": fedex_amounts(workbook[f"{year} Ground Retail Rates"],
                                        "FedEx Ground and FedEx Home Delivery (Contiguous U.S.; Alaska and Hawaii)"),
                "2DAY": fedex_amounts(workbook[f"{year} U.S. Retail Rates"], "FedEx 2Day®"),
            },
        }
    return result


def build(directory):
    reference = sourced_rates(directory)
    for carrier in ("UPS", "FEDEX_2026", "FEDEX_2027"):
        reference[carrier]["services"] = {
            service: summarize(rows) for service, rows in reference[carrier]["services"].items()
        }
    return reference


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "references" / "carrier_retail_v1.json")
    args = parser.parse_args()
    args.output.write_text(json.dumps(build(args.directory), separators=(",", ":")) + "\n")
