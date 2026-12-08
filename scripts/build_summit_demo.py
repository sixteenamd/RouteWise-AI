"""Rebuild the small fictional demo dataset without changing academic training data."""

import argparse
import json
from pathlib import Path

from src.education.demo_history import generate_demo


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(generate_demo(), indent=2) + "\n", encoding="utf-8")
