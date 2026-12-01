"""Export aggregate metrics and de-identified display geometry for Streamlit."""

import argparse
import json
from pathlib import Path

from src.routing.model import METHODS, Route, sequence
from src.routing.train import read_json

SOURCE = "https://registry.opendata.aws/amazon-last-mile-challenges/"


def export(routes, model, evaluation):
    metros = {}
    for record in routes.values():
        if len(record["stops"]) < 20:
            continue
        route = Route.from_record(record)
        current = metros.get(route.metro)
        if current is None or len(route.stops) < len(current.stops):
            metros[route.metro] = route

    examples = []
    for metro, route in sorted(metros.items()):
        examples.append({
            "name": f"{metro} example",
            "date": route.date,
            "metro": metro,
            "stops": [
                {"stop": "Depot" if index == 0 else f"Stop {index}",
                 "x_km": round(float(x), 1), "y_km": round(float(y), 1)}
                for index, (x, y) in enumerate(route.xy)
            ],
            "sequences": {method: sequence(route, method, model["weights"]) for method in METHODS},
        })

    return {
        "schema_version": 1, "model_id": "amazon-stop-ranker-v1", "source_url": SOURCE,
        "evaluation": evaluation, "examples": examples,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("routes")
    parser.add_argument("model")
    parser.add_argument("evaluation")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = export(read_json(args.routes), read_json(args.model), read_json(args.evaluation))
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
