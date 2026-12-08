"""Build rounded per-pound statistics. Original carrier guides remain local."""
import argparse
import json
from math import ceil, floor
from pathlib import Path
from statistics import median

from build_carrier_rates import sourced_rates

ZONE_GROUPS = (tuple(range(2, 9)), (2, 3, 4), (5, 6), (7, 8))


def summary(values):
    return [floor(min(values) / 100) * 100, round(median(values) / 100) * 100,
            ceil(max(values) / 100) * 100]


def build(directory):
    profiles = sourced_rates(directory)
    for profile in profiles.values():
        if not isinstance(profile, dict):
            continue
        profile["services"] = {
            name: {str(weight): [summary([rows[str(weight)][zone - 2] for zone in zones])
                                 for zones in ZONE_GROUPS] for weight in range(1, 71)}
            for name, rows in profile["services"].items()
        }
    profiles["version"] = 2
    # A two-cell sample is retained separately as a manual validation excerpt, not
    # as a reconstruction of the carrier's exact tariff.
    return profiles


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--output", type=Path, default=Path("references/carrier_precision_v2.json"))
    args = cli.parse_args()
    args.output.write_text(json.dumps(build(args.directory), separators=(",", ":")) + "\n")
