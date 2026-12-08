"""Build the offline Natural Earth overlay using pyshp and the documented ZIP inputs."""
import argparse
import gzip
import json
from hashlib import sha256
from pathlib import Path

import shapefile

DIGESTS = {
    "cities": "9022c3be867be79c44bd6fc6ff4dcc210e85ffee13b033bf4d1d87d83c9ee6b4",
    "roads": "880b235383a1e1ccf33f4ea6f82b6755a2ffbce07e3974e412b43e88fe954ae9",
    "lakes": "f28d42c286d96b57a17aac2cbeb432f8c65532c20063495711fbc64e24666df3",
    "rivers": "c607d9d7e7702827a7996fff6dc17b87a338c5ed3b52d12c402e0c9669cc7b56",
    "relief": "a6e7ac257f6f0847ed80e6dc6e776441456652c093cfe90c7bf26dc8069f0d03",
}


def rounded(coords):
    if isinstance(coords, (tuple, list)):
        return [rounded(value) for value in coords]
    return round(coords, 3)


def relevant(bbox):
    return bbox[0] < -64 and bbox[2] > -128 and bbox[1] < 51 and bbox[3] > 23


def include(name, row):
    data = row.record.as_dict()
    if name == "roads":
        return data["sov_a3"] == "USA" and (data["prefix"] == "I" or
                                          data["type"] == "Major Highway" and data["scalerank"] <= 4)
    if name == "relief":
        return data["REGION"] == "North America" and data["FEATURECLA"] in {"Range/mtn", "Plateau", "Desert"}
    return True


def build(directory):
    output = {}
    for name, expected in DIGESTS.items():
        path = directory / f"{name}.zip"
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unexpected Natural Earth archive for {name}.")
        with shapefile.Reader(str(path), encodingErrors="replace") as source:
            if name == "cities":
                output[name] = [{"name": row["NAME"], "position": [row["LONGITUDE"], row["LATITUDE"]],
                                 "rank": row["SCALERANK"]} for row in source.iterRecords() if row["ISO_A2"] == "US"]
                continue
            features = []
            for row in source.iterShapeRecords():
                if hasattr(row.shape, "bbox") and relevant(row.shape.bbox) and include(name, row):
                    geometry = row.shape.__geo_interface__
                    geometry["coordinates"] = rounded(geometry["coordinates"])
                    features.append({"type": "Feature", "geometry": geometry, "properties": {}})
            output[name] = {"type": "FeatureCollection", "features": features}
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--output", type=Path, default=Path("references/shipment_basemap_v1.json.gz"))
    args = cli.parse_args()
    args.output.write_bytes(gzip.compress(json.dumps(build(args.directory), separators=(",", ":")).encode(), mtime=0))
