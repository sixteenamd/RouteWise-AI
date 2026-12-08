"""Prepare the public Census state outlines used behind the shipment map."""
import argparse
import gzip
import json
from hashlib import sha256
from pathlib import Path

import shapefile

SOURCE = "https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_state_20m.zip"
SOURCE_SHA256 = "7bc773d83c01b6df69b8aada9c2b5983d97f22f4551947cc5c00b87c663223ef"
OUT = Path(__file__).resolve().parents[1] / "references" / "census_state_boundaries_2024.geojson.gz"


def round_points(value):
    if isinstance(value, (tuple, list)):
        return [round_points(item) for item in value]
    return round(value, 4)


def build(archive):
    if sha256(archive.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError(f"Expected pinned Census archive from {SOURCE}")
    features = []
    with shapefile.Reader(str(archive)) as states:
        for row in states.iterShapeRecords():
            geometry = row.shape.__geo_interface__
            geometry["coordinates"] = round_points(geometry["coordinates"])
            features.append({"type": "Feature", "geometry": geometry, "properties": {"state": row.record["STUSPS"]}})
    payload = {"type": "FeatureCollection", "features": features}
    OUT.write_bytes(gzip.compress(json.dumps(payload, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    build(parser.parse_args().archive)
