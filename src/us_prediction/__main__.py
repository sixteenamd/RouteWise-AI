"""Local entry point for auditing and training."""

import argparse
import hashlib
import json
from pathlib import Path

from src.us_prediction.artifact import save_candidate
from src.us_prediction.ingest import read_shipments
from src.us_prediction.train import as_utc, chronological_cohorts, cohort_audit, fit_objective
from src.us_prediction.weather import load_archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("audit", "train"))
    parser.add_argument("shipments", type=Path)
    parser.add_argument("--mapping", type=Path)
    parser.add_argument("--weather", type=Path)
    parser.add_argument("--calibration-start")
    parser.add_argument("--holdout-start")
    parser.add_argument("--holdout-end")
    parser.add_argument("--observed-through")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--confirm-permissioned-data", action="store_true")
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, OSError) as error:
        # Filesystem diagnostics can include sensitive file names.
        parser.exit(2, f"{error if isinstance(error, ValueError) else 'Local file operation failed.'}\n")


def run(args):
    if args.mapping:
        try:
            mapping = json.loads(args.mapping.read_text())
        except (ValueError, OSError):
            raise ValueError("Unable to read the shipment column mapping.") from None
    else:
        mapping = None

    before = file_sha256(args.shipments) if args.command == "train" else None
    frame, audit = read_shipments(args.shipments, mapping)
    if args.command == "audit":
        print(json.dumps(audit, indent=2))
        return
    if not args.confirm_permissioned_data or args.output is None:
        raise ValueError("Training requires permissioned data confirmation and a private output directory.")
    if before != file_sha256(args.shipments):
        raise ValueError("The input export changed while being read.")
    dates = ("calibration_start", "holdout_start", "holdout_end", "observed_through")
    cutoffs = {field: as_utc(getattr(args, field)) for field in dates}
    cohorts = chronological_cohorts(frame, **cutoffs)
    archive, weather_digest = load_archive(args.weather) if args.weather else (None, None)
    provenance = {
        **{field: cutoff.isoformat() for field, cutoff in cutoffs.items()},
        "shipments_sha256": before, "mapping_sha256": hashlib.sha256(
            json.dumps(mapping, sort_keys=True).encode()
        ).hexdigest(),
        "weather_sha256": weather_digest,
    }
    reports = {}
    if args.output.exists():
        raise ValueError("Choose a new private output directory for each training run.")
    args.output.mkdir(parents=True, mode=0o700)
    for objective in ("duration", "delay"):
        result, report = fit_objective(cohorts, objective, archive)
        reports[objective] = report
        if result is not None:
            save_candidate(args.output, objective, result, provenance)
    (args.output / "evaluation.json").write_text(
        json.dumps({"audit": audit, "windows": cohort_audit(frame, **cutoffs),
                    "provenance": provenance, "objectives": reports},
                   indent=2, allow_nan=False) + "\n"
    )
    print("Local evaluation report written. Review coverage and results before enabling inference.")


def file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


if __name__ == "__main__":
    main()
