"""Compare the estimator with independently checked carrier publication cells."""
import json
from datetime import date
from statistics import mean

from src.education.pricing import price_estimate

SAMPLE = {"origin_zip": "90210", "destination_zip": "80202", "weight": 8,
          "length": 14, "width": 10, "height": 8, "shipping_date": date(2026, 12, 7)}

# These prices were checked against USPS companion CSVs and the published UPS/FedEx PDFs.
# The carrier zone is supplied only for testing the cell logic, never inferred for the sample ZIPs.
CHECKS = (
    ("USPS", "GROUND_ADVANTAGE", 1, 1540), ("USPS", "GROUND_ADVANTAGE", 8, 3455),
    ("USPS", "PRIORITY_MAIL", 1, 1705), ("USPS", "PRIORITY_MAIL", 8, 5380),
    ("UPS", "GROUND", 2, 1541), ("UPS", "GROUND", 5, 2305), ("UPS", "GROUND", 8, 3128),
    ("UPS", "2ND_DAY_AIR", 202, 2996), ("UPS", "2ND_DAY_AIR", 205, 5882), ("UPS", "2ND_DAY_AIR", 208, 9171),
    ("FEDEX", "GROUND", 2, 1655), ("FEDEX", "GROUND", 4, 1991), ("FEDEX", "GROUND", 8, 3482),
    ("FEDEX", "2DAY", 4, 5209), ("FEDEX", "2DAY", 8, 12150),
)

UNSUPPORTED = (
    ("FEDEX", "GROUND", {"destination_zip": "96813"}),
    ("UPS", "GROUND", {"origin_zip": "00000"}),
    ("FEDEX", "2DAY", {"shipping_date": date(2026, 3, 15)}),
    ("USPS", "PRIORITY_MAIL", {"shipping_date": date(2027, 1, 17)}),
    ("UPS", "GROUND", {"weight": 71}),
    ("FEDEX", "GROUND", {"length": 49}),
)


def audit():
    rows = []
    for carrier, service, zone, cell in CHECKS:
        offer = price_estimate(SAMPLE, carrier, service, confirmed_zone=zone)
        low, high = offer["low_cents"], offer["high_cents"]
        rows.append({"carrier": carrier, "service": service, "zone": zone, "reference_cents": cell,
                     "low_cents": low, "high_cents": high, "interval_error_cents": max(0, low - cell, cell - high),
                     "midpoint_error_cents": abs((high + low) / 2 - cell)})
    rejected = sum(price_estimate(SAMPLE | overrides, carrier, service) is None
                   for carrier, service, overrides in UNSUPPORTED)
    return {
        "checked_cells": len(rows),
        "range_misses": sum(row["interval_error_cents"] > 0 for row in rows),
        "mean_interval_error_cents": mean(row["interval_error_cents"] for row in rows),
        "mean_midpoint_absolute_error_cents": mean(row["midpoint_error_cents"] for row in rows),
        "unsupported_cases": len(UNSUPPORTED), "unsupported_rejected": rejected,
        "results": rows,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
