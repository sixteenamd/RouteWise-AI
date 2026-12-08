"""Validate educational estimates against carrier tariff examples and unsupported cases."""
import csv
import json
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import mean, median
import argparse

from scripts.check_price_cells import CHECKS, SAMPLE, UNSUPPORTED
from src.education.precision_pricing import FEDEX_LANES, precise_estimate
from src.education.pricing import price_estimate

# Read from the separately published 2026 FedEx PDF (Ground pp. 76–78, Express
# zone pages). Each row starts at zone 2. The price-profile builder uses XLSX.
FEDEX_PDF = {
    "GROUND": {1: (1385, 1441, 1502, 1560, 1614, 1642, 1659),
               9: (1655, 1815, 1991, 2624, 2693, 3168, 3482),
               21: (2231, 2542, 2883, 4102, 5325, 6313, 7349)},
    "2DAY": {1: (2646, 2774, 2944, 3594, 4280, 4604, 4697),
             9: (3531, 4164, 5209, 7695, 10268, 11713, 12150),
             21: (5839, 6868, 8868, 13629, 19395, 21842, 22303)},
}
PACKAGES = {
    1: {"weight": 0.6, "length": 8, "width": 5, "height": 3},
    9: {},
    21: {"weight": 15, "length": 20, "width": 14, "height": 10},
}


def audit():
    rows = []

    def add(carrier, service, shipment, expected, *, fixed_zone=None, price_zone=None, address=None, scope=""):
        old = price_estimate(shipment, carrier, service)
        new = precise_estimate(shipment, carrier, service, confirmed_zone=fixed_zone, address_type=address)
        rows.append({
            "carrier": carrier, "service": service, "origin": shipment["origin_zip"], "destination": shipment["destination_zip"],
            "ship_date": shipment["shipping_date"].isoformat(), "actual_lb": shipment["weight"],
            **{field: shipment[field] for field in ("length", "width", "height")},
            "address_assumption": address, "scope": scope, "reference_zone": price_zone,
            "zone_evidence": new["zone_evidence"] if new else None, "zone_candidates": new["zones"] if new else None,
            "billable_weight": new["bracket"] if new else None, "old_width": old["high_cents"] - old["low_cents"] if old else None,
            "new_width": new["high_cents"] - new["low_cents"] if new else None,
            "central_cents": new["central_cents"] if new else None, "reference_cents": expected,
            "inside": new["low_cents"] <= expected <= new["high_cents"] if expected is not None and new else None,
            "supported": bool(new),
        })
    for (origin, destination), (ground, express) in FEDEX_LANES.items():
        for bracket, package in PACKAGES.items():
            shipment = SAMPLE | {"origin_zip": origin, "destination_zip": destination} | package
            for service, zone in (("GROUND", ground), ("2DAY", express)):
                add("FEDEX", service, shipment, FEDEX_PDF[service][bracket][zone - 2],
                    price_zone=zone, address="residential" if bracket == 1 else "commercial" if bracket == 21 else None,
                    scope="Official lane zone and published retail tariff cell")

    for carrier, service, zone, expected in CHECKS:
        if carrier == "FEDEX":
            continue
        add(carrier, service, SAMPLE, expected, fixed_zone=zone, price_zone=zone,
            scope="Independent tariff cell with supplied zone")
    for origin, destination in (("10001", "10002"), ("10001", "02108"), ("10001", "20001"),
                                ("90210", "85004"), ("60601", "75201"), ("98101", "33101"),
                                ("38103", "90012"), ("89101", "90012")):
        for service in ("GROUND_ADVANTAGE", "PRIORITY_MAIL"):
            add("USPS", service, SAMPLE | {"origin_zip": origin, "destination_zip": destination}, None,
                scope="ZIP-prefix uncertainty and distance boundary")
    for carrier, service, fields in UNSUPPORTED:
        add(carrier, service, SAMPLE | fields, None, scope="Unsupported input")
    add("FEDEX", "2DAY", SAMPLE | {"shipping_date": date(2027, 1, 4)}, None,
        scope="FedEx 2027 rates with December lane snapshot expired")

    paired = [r for r in rows if r["old_width"] is not None and r["new_width"] is not None]
    checked = [r for r in rows if r["inside"] is not None]
    absolute = [abs(r["central_cents"] - r["reference_cents"]) for r in checked]
    metrics = {
        "cases": len(rows), "checked_tariff_values": len(checked),
        "old_mean_width_usd": mean(r["old_width"] for r in paired) / 100,
        "new_mean_width_usd": mean(r["new_width"] for r in paired) / 100,
        "new_median_width_usd": median(r["new_width"] for r in paired) / 100,
        "central_mae_usd": mean(absolute) / 100,
        "central_mape_pct": mean(error / row["reference_cents"] for error, row in zip(absolute, checked)) * 100,
        "reference_inside_pct": mean(r["inside"] for r in checked) * 100,
        "supported_by_carrier": dict(Counter(r["carrier"] for r in rows if r["supported"])),
        "total_by_carrier": dict(Counter(r["carrier"] for r in rows)),
        "unsupported": sum(not r["supported"] for r in rows),
    }
    return metrics, rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args()
    summary, cases = audit()
    if args.csv:
        with args.csv.open("w", newline="", encoding="utf-8") as sink:
            output = csv.DictWriter(sink, fieldnames=cases[0].keys())
            output.writeheader()
            output.writerows(cases)
    print(json.dumps(summary, indent=2))
