"""Fit a pairwise next-stop ranker and evaluate complete route rollouts."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.stats import kendalltau
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from src.routing.model import METHODS, Route, RouteFeatures, sequence

VALIDATION_START = "2018-08-20"
FORWARD_START = "2018-08-27"


def read_json(path):
    def unique_keys(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError(f"Duplicate JSON key in {path}.")
        return result

    with Path(path).open(encoding="utf-8") as file:
        return json.load(file, object_pairs_hook=unique_keys)


def selected_routes(records, labels):
    if set(records) != set(labels):
        raise ValueError("Route and label IDs differ.")
    for route_id, record in records.items():
        route = Route.from_record(record)
        yield route, route.reference(labels[route_id]["actual"])


def fit(routes):
    rng = np.random.default_rng(42)
    differences = []
    for route, observed in routes:
        features = RouteFeatures(route)
        for step in range(0, len(observed) - 2, 4):
            current = observed[step]
            previous = observed[max(step - 1, 0)]
            remaining = np.sort(observed[step + 1:])
            rows = features.candidates(current, previous, remaining)
            positive = np.flatnonzero(remaining == observed[step + 1])[0]
            other = np.flatnonzero(np.arange(len(remaining)) != positive)
            nearest = other[np.argsort(features.dist[current, remaining[other]], kind="stable")[:4]]
            sampled = rng.choice(other, min(4, len(other)), replace=False)
            negatives = np.union1d(nearest, sampled)
            differences.append(rows[positive] - rows[negatives])

    positive_pairs = np.concatenate(differences)
    scale = StandardScaler(with_mean=False).fit(positive_pairs).scale_
    pairs = np.concatenate((positive_pairs, -positive_pairs)) / scale
    y = np.repeat([1, 0], len(positive_pairs))
    ranker = LogisticRegression(fit_intercept=False, max_iter=250).fit(pairs, y)
    return (ranker.coef_[0] / scale).tolist()


def route_metrics(order, observed):
    if len(order) != len(observed) or order[0] != 0 or set(order) != set(observed):
        raise ValueError("Invalid predicted route.")
    rank = {stop: index for index, stop in enumerate(observed)}
    edges = set(zip(observed, observed[1:]))
    return {
        "kendall_tau": float(kendalltau(range(len(order) - 1), [rank[i] for i in order[1:]]).statistic)
        if len(order) > 2 else 1.0,
        "edge_agreement": sum(edge in edges for edge in zip(order, order[1:])) / len(edges),
    }


def evaluate(routes, weights):
    groups = defaultdict(list)
    for route, observed in routes:
        features = RouteFeatures(route)
        metrics = {
            method: route_metrics(sequence(route, method, weights, features), observed)
            for method in METHODS
        }
        for group in ("all", f"metro:{route.metro}", f"month:{route.date[:7]}"):
            groups[group].append(metrics)
        if route.date >= FORWARD_START:
            groups["forward"].append(metrics)
    return {
        group: {
            "routes": len(rows),
            "valid_routes_per_method": len(rows),
            "methods": {
                method: {
                    metric: float(np.mean([row[method][metric] for row in rows]))
                    for metric in ("kendall_tau", "edge_agreement")
                } for method in METHODS
            },
        } for group, rows in sorted(groups.items())
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["fit", "evaluate"])
    parser.add_argument("--routes", type=Path, required=True)
    parser.add_argument("--sequences", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--metrics", type=Path, required=True)
    args = parser.parse_args()
    routes = list(selected_routes(read_json(args.routes), read_json(args.sequences)))
    if args.mode == "fit":
        training = [(route, ranks) for route, ranks in routes if route.date < VALIDATION_START]
        validation = [(route, ranks) for route, ranks in routes if route.date >= VALIDATION_START]
        weights = fit(training)
        args.model.write_text(json.dumps({
            "schema_version": 1,
            "weights": weights,
            "training_routes": len(training),
            "training_input_sha256": sha256(args.routes.read_bytes()).hexdigest(),
            "training_labels_sha256": sha256(args.sequences.read_bytes()).hexdigest(),
        }, indent=2) + "\n")
        metrics = evaluate(validation, weights)
    else:
        weights = read_json(args.model)["weights"]
        metrics = evaluate(routes, weights)
    args.metrics.write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
