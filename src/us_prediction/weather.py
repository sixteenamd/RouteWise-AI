"""Offline, point-in-time joins against a normalized NOAA archive extract."""

from datetime import timedelta
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd

from src.us_prediction.ingest import REGIONS, parse_timestamp

SOURCES = ("NOAA_GHCN", "NOAA_HRRR")
VALUES = ("temperature_c", "precipitation_mm", "wind_mps")
WEATHER_FEATURES = tuple(
    f"{end}_{kind}_{value}"
    for end in ("origin", "destination")
    for kind in ("observation", "forecast")
    for value in VALUES
)


@lru_cache(maxsize=2)
def _parse_archive(contents):
    fields = ["source", "region", "issued_at", "available_at", "valid_at", *VALUES]
    try:
        frame = pd.read_csv(BytesIO(contents), dtype="string", usecols=fields)
    except (ValueError, OSError):
        raise ValueError("Invalid NOAA archive schema.") from None
    if not frame.source.isin(SOURCES).all() or not frame.region.isin(REGIONS).all():
        raise ValueError("Unsupported archive source or region.")
    times = ["issued_at", "available_at", "valid_at"]
    for field in times:
        frame[field] = parse_timestamp(frame[field])
    observation = frame.source.eq("NOAA_GHCN")
    if (
        frame[times].isna().any().any()
        or frame.available_at.lt(frame.issued_at).any()
        or (observation & frame.issued_at.lt(frame.valid_at)).any()
        or (~observation & frame.valid_at.lt(frame.issued_at)).any()
        or frame.duplicated(["source", "region", *times]).any()
    ):
        raise ValueError("Invalid or ambiguous NOAA archive timing.")
    for field in VALUES:
        numbers = pd.to_numeric(frame[field], errors="coerce").astype(float)
        bad = ~np.isfinite(numbers) | (numbers.lt(0) if field != "temperature_c" else False)
        if (frame[field].notna() & bad).any():
            raise ValueError("Invalid NOAA weather measurement.")
        frame[field] = numbers
    return frame.sort_values(["valid_at", "available_at", "issued_at"])


def load_archive(path):
    contents = Path(path).read_bytes()
    return _parse_archive(contents).copy(), sha256(contents).hexdigest()


def weather_features(shipments, archive):
    """Select recent observations and forecasts valid six hours after the cutoff hour."""
    result = pd.DataFrame(np.nan, index=shipments.index, columns=list(WEATHER_FEATURES))
    groups = dict(tuple(archive.groupby(["region", "source"])))
    for idx, shipment in shipments.iterrows():
        cutoff = pd.Timestamp(shipment.accepted_at).as_unit("ns")
        target = cutoff.floor("h") + timedelta(hours=6)
        for end in ("origin", "destination"):
            region = shipment[f"{end}_region"]
            for source, kind in zip(SOURCES, ("observation", "forecast")):
                candidates = groups.get((region, source))
                if candidates is None:
                    continue
                known = candidates.available_at.le(cutoff)
                if kind == "observation":
                    valid = candidates.valid_at.between(cutoff - timedelta(days=3), cutoff)
                else:
                    valid = candidates.valid_at.eq(target)
                matches = candidates.loc[known & valid]
                if not matches.empty:
                    result.loc[idx, [f"{end}_{kind}_{value}" for value in VALUES]] = (
                        matches.iloc[-1][list(VALUES)].to_numpy(dtype=float)
                    )
    return result
