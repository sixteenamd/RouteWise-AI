"""Build the display-only NWS county and public forecast-zone index from official shapefiles."""

import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path

import shapefile
from shapely import orient_polygons, set_precision
from shapely.geometry import shape


def index(counties, forecast_zones):
    boundaries = defaultdict(list)
    for kind, source in (("county", counties), ("forecast", forecast_zones)):
        with shapefile.Reader(str(source), encoding="latin1") as reader:
            for feature in reader.iterShapeRecords():
                props = feature.record.as_dict()
                identifier = props["STATE"] + ("C" + props["FIPS"][-3:] if kind == "county" else "Z" + props["ZONE"])
                geometry = shape(feature.shape.__geo_interface__).buffer(0).simplify(.012, preserve_topology=True)
                geometry = orient_polygons(set_precision(geometry, .0001))
                if not geometry.is_empty:
                    polygons = geometry.geoms if geometry.geom_type == "MultiPolygon" else (geometry,)
                    for polygon in polygons:
                        boundaries[f"{kind}/{identifier}"].append(polygon.__geo_interface__["coordinates"])
    return {key: {"type": "MultiPolygon", "coordinates": coordinates} for key, coordinates in boundaries.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("county_shapefile", type=Path)
    parser.add_argument("public_forecast_zone_shapefile", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    payload = json.dumps(index(args.county_shapefile, args.public_forecast_zone_shapefile),
                         sort_keys=True, separators=(",", ":")).encode()
    args.output.write_bytes(gzip.compress(payload, compresslevel=9, mtime=0))


if __name__ == "__main__":
    main()
