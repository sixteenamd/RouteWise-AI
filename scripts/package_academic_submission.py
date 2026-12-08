"""Produce separate academic and Summit Goods archives from the project sources."""

import argparse
import csv
import gzip
import json
import shutil
import subprocess
import sys
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
V2_CONTENT_DIGEST = "5e203849d66ea09ab2afa0752e90ad1409a16e7ef1859562efc4b9aa96bf9229"
EXTRA_DOCS = (
    "ACADEMIC_SUBMISSION.md", "DELIVERY_DEADLINES.md", "HYBRID_SHIPPING_DATA.md", "PRECISION_PRICING.md",
    "PUBLIC_SHIPPING_DATA.md", "US_SIMULATION.md", "US_PREDICTION.md", "ROUTING_PROTOCOL.md", "US_ROUTING_RESULTS.md",
)


def run(script, *args, output=None):
    subprocess.run([sys.executable, "-m", f"scripts.{script}", *(str(arg) for arg in args)],
                   cwd=ROOT, stdout=output, check=True)


def verify_rows(v2, v3):
    with gzip.open(v2, "rb") as source:
        digest = sha256()
        for page in iter(lambda: source.read(1 << 20), b""):
            digest.update(page)
    if digest.hexdigest() != V2_CONTENT_DIGEST:
        raise ValueError("The v2 parent rows differ from the approved academic dataset.")
    with gzip.open(v2, "rt", newline="") as parent, gzip.open(v3, "rt", newline="") as extended:
        left, right = csv.reader(parent), csv.reader(extended)
        fields = next(left)
        if next(right)[:len(fields)] != fields:
            raise ValueError("The extension changed the original schema.")
        total = 0
        for original, new in zip_longest(left, right):
            if original is None or new is None or original != new[:len(fields)]:
                raise ValueError("The extension changed the original rows.")
            total += 1
    if total != 120_000:
        raise ValueError("Unexpected academic row count.")
    return digest.hexdigest()


def zip_directory(source, target):
    with ZipFile(target, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(source.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(source))
    with ZipFile(target) as archive:
        if archive.testzip():
            raise ValueError("A submission archive could not be verified.")


def package(output, existing_v2=None):
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        parent = existing_v2 or scratch / "v2"
        if not existing_v2:
            run("build_hybrid_shipments", "--pricing-version", 2, "--output", parent,
                "--seed", 182071, "--rows-per-year", 30000)
        academic = scratch / "academic"
        run("build_deadline_extension", "--input", parent, "--output", academic, "--seed", 271828)
        digest = verify_rows(parent / "generated_shipments.csv.gz", academic / "generated_shipments.csv.gz")
        for path in parent.glob("*.csv"):
            if path.name != "synthetic_sample.csv":
                shutil.copyfile(path, academic / path.name)
        for name in EXTRA_DOCS:
            shutil.copyfile(ROOT / name, academic / name)
        shutil.copyfile(parent / "manifest.json", academic / "parent-v2-manifest.json")
        shutil.copyfile(ROOT / "models/us_simulation_public/results.json", academic / "active-model-evaluation.json")
        with (academic / "pricing-audit.json").open("w", encoding="utf-8") as stream:
            run("audit_precision", "--csv", academic / "pricing-audit-cases.csv", output=stream)
        sources = academic / "reproduction"
        sources.mkdir()
        for script in ("build_hybrid_shipments", "build_deadline_extension", "audit_precision",
                       "check_price_cells", "package_academic_submission"):
            shutil.copyfile(ROOT / "scripts" / f"{script}.py", sources / f"{script}.py")
        (academic / "verification.json").write_text(json.dumps({"original_rows_preserved": 120_000,
            "parent_uncompressed_csv_sha256": digest}, indent=2) + "\n", encoding="utf-8")
        zip_directory(academic, output / "routewise-academic-dataset-v3.zip")

        demo = scratch / "demo"
        demo.mkdir()
        fixture = demo / "summit_goods_demo.json"
        run("build_summit_demo", fixture)
        if fixture.read_bytes() != (ROOT / "references/summit_goods_demo.json").read_bytes():
            raise ValueError("Summit demo did not reproduce its checked-in seed output.")
        for path in ("DEMO_GUIDE.md", "scripts/build_summit_demo.py", "src/education/demo_history.py"):
            shutil.copyfile(ROOT / path, demo / Path(path).name)
        zip_directory(demo, output / "summit-goods-fictional-demo.zip")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--existing-v2", type=Path)
    args = parser.parse_args()
    package(args.output.resolve(), args.existing_v2.resolve() if args.existing_v2 else None)
