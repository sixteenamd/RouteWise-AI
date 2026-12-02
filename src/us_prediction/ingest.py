"""Local ingestion of partner-deidentified domestic parcel records."""

import csv
import re
from pathlib import Path

import numpy as np
import pandas as pd

TIMESTAMPS = ("accepted_at", "delivered_at", "observed_at", "promised_at", "promise_recorded_at")
MEASURES = ("weight_oz", "length_in", "width_in", "height_in")
REGIONS = tuple("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split())
SERVICES = {
    "USPS": ("GROUND_ADVANTAGE", "PRIORITY_MAIL", "PRIORITY_MAIL_EXPRESS", "MEDIA_MAIL"),
    "UPS": ("GROUND", "GROUND_SAVER", "NEXT_DAY_AIR", "2ND_DAY_AIR", "3_DAY_SELECT"),
    "FEDEX": ("GROUND", "HOME_DELIVERY", "GROUND_ECONOMY", "STANDARD_OVERNIGHT",
              "PRIORITY_OVERNIGHT", "2DAY", "EXPRESS_SAVER"),
}
REQUIRED = (
    "shipment_id", "origin_country", "destination_country", "origin_region",
    "destination_region", "carrier", "service", "status", "accepted_at", "observed_at",
)
OPTIONAL = tuple(field for field in TIMESTAMPS if field not in REQUIRED) + MEASURES
SENSITIVE = re.compile(
    r"track|name|address|email|phone|postal|zip|street|customer|recipient|"
    r"orderid|ordernumber|account|reference|buyer|contact|latitude|longitude|token|password"
)
OPAQUE_ID = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
STATUSES = ("delivered", "undelivered", "censored")


def parse_timestamp(values):
    strings = values.astype("string").str.strip()
    explicit_offset = strings.str.fullmatch(
        r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,9})?)?(?:Z|[+-]\d{2}:\d{2})",
        na=False,
    )
    return pd.to_datetime(strings.where(explicit_offset), format="ISO8601", utc=True, errors="coerce")


def read_table(path):
    """Read values locally and replace parser errors that may contain private fields."""
    try:
        path = Path(path)
        if path.suffix.lower() == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as source:
                header = next(csv.reader(source), [])
                if len(header) != len(set(header)):
                    raise ValueError("Ambiguous CSV headers.")
                source.seek(0)
                return pd.read_csv(source, dtype="string", keep_default_na=False)
        if path.suffix.lower() == ".parquet":
            return pd.read_parquet(path)
    except Exception:
        raise ValueError("Unable to read the local dataset.") from None
    raise ValueError("Expected a CSV or Parquet file.")


def read_shipments(path, mapping=None):
    return validate_shipments(read_table(path), mapping)


def validate_shipments(raw, mapping=None):
    """Return accepted records and aggregate-only diagnostics."""
    fields = REQUIRED + OPTIONAL
    mapping = mapping if mapping is not None else {}
    if not isinstance(mapping, dict) or any(
        field not in fields or not isinstance(header, str) for field, header in mapping.items()
    ):
        raise ValueError("Invalid shipment column mapping.")
    sources = {field: mapping.get(field, field) for field in fields}
    if len(set(sources.values())) != len(fields) or not raw.columns.is_unique:
        raise ValueError("Shipment column names must be unambiguous.")
    if any(SENSITIVE.search(re.sub(r"[^a-z0-9]", "", str(header).lower()))
           for header in raw.columns):
        raise ValueError("Remove sensitive columns before importing the export.")
    missing = [field for field in REQUIRED if sources[field] not in raw]
    if missing:
        raise ValueError("Missing required fields: " + ", ".join(missing))

    frame = pd.DataFrame({
        field: raw[sources[field]].astype("string").str.strip().replace("", pd.NA)
        if sources[field] in raw else pd.Series(pd.NA, index=raw.index, dtype="string")
        for field in fields
    })
    report = {
        "input_rows": len(frame),
        "discarded_columns": len(set(raw.columns) - set(sources.values())),
        "missing": {field: int(frame[field].isna().sum()) for field in fields},
    }
    invalid = {}
    invalid["shipment_id"] = ~frame.shipment_id.str.fullmatch(OPAQUE_ID, na=False)
    invalid["duplicate_id"] = frame.shipment_id.notna() & frame.shipment_id.duplicated(keep=False)
    invalid["geography"] = ~(
        frame.origin_country.eq("US").fillna(False) & frame.destination_country.eq("US").fillna(False)
        & frame.origin_region.isin(REGIONS) & frame.destination_region.isin(REGIONS)
    )
    supported_service = pd.Series(False, index=frame.index)
    for carrier, services in SERVICES.items():
        supported_service |= frame.carrier.eq(carrier).fillna(False) & frame.service.isin(services)
    invalid["carrier_or_service"] = ~supported_service
    invalid["status"] = ~frame.status.isin(STATUSES)
    delivered = frame.status.eq("delivered").fillna(False)
    for field in TIMESTAMPS:
        parsed = parse_timestamp(frame[field])
        invalid[field] = frame[field].notna() & parsed.isna()
        frame[field] = parsed

    invalid["outcome_chronology"] = (
        frame.accepted_at.isna() | frame.observed_at.isna()
        | frame.observed_at.lt(frame.accepted_at)
        | (delivered & (frame.delivered_at.isna() | frame.delivered_at.lt(frame.accepted_at)
                        | frame.delivered_at.gt(frame.observed_at)))
        | (~delivered & frame.delivered_at.notna())
    )
    # Invalid or unavailable promises exclude records from the delay cohort only.
    bad_promise = (
        invalid.pop("promised_at") | invalid.pop("promise_recorded_at")
        | frame.promise_recorded_at.isna() | frame.promised_at.isna()
        | frame.promise_recorded_at.gt(frame.accepted_at)
        | frame.promised_at.lt(frame.accepted_at)
    )
    report["invalid_or_missing_original_promise"] = int(bad_promise.sum())
    frame.loc[bad_promise, ["promised_at", "promise_recorded_at"]] = pd.NaT

    for field in MEASURES:
        value = pd.to_numeric(frame[field], errors="coerce").astype(float)
        bad = ~np.isfinite(value) | value.le(0)
        report.setdefault("invalid_optional_measure", {})[field] = int((frame[field].notna() & bad).sum())
        frame[field] = value.mask(bad)

    failures = pd.DataFrame(invalid)
    accepted = frame.loc[~failures.any(axis=1)].reset_index(drop=True)
    report["invalid"] = {field: int(count) for field, count in failures.sum().items()}
    report["accepted_rows"] = len(accepted)
    report["status_counts"] = {status: int(accepted.status.eq(status).sum()) for status in STATUSES}
    report["delivered_with_original_promise"] = int(
        (accepted.status.eq("delivered") & accepted.promised_at.notna()).sum()
    )
    return accepted, report
