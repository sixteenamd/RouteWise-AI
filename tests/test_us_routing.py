import json
from pathlib import Path

import numpy as np
import pytest

from src.routing.export_research import export
from src.routing.model import METHODS, Route, RouteFeatures, sequence
from src.routing.train import fit, read_json, route_metrics, selected_routes


def sample():
    return {
        "station_code": "DLA3", "date_YYYY_MM_DD": "2018-08-20", "route_score": "High",
        "stops": {
            "A": {"type": "Station", "lat": 34, "lng": -118},
            **{str(i): {"type": "Dropoff", "lat": 34 + i / 1000,
                        "lng": -118, "zone_id": "first" if i < 11 else "second"}
               for i in range(1, 20)},
        },
    }


def test_fit_rollout_and_example_contract():
    record = sample()
    route = Route.from_record(record)
    observed = route.reference({"A": 0, **{str(i): i for i in range(1, 20)}})
    weights = fit([(route, observed)])
    assert route_metrics(observed, observed) == {"kendall_tau": 1.0, "edge_agreement": 1.0}
    for method in METHODS:
        order = sequence(route, method, weights)
        assert order[0] == 0
        assert sorted(order) == list(range(20))
        assert -1 <= route_metrics(order, observed)["kendall_tau"] <= 1

    result = export({"original-id": record}, {"weights": weights}, {})
    example = result["examples"][0]
    assert set(example["sequences"]) == set(METHODS)
    assert "original-id" not in json.dumps(result)
    assert example["stops"][0] == {"stop": "Depot", "x_km": 0.0, "y_km": 0.0}


def test_outcome_fields_do_not_change_features():
    record = sample()
    before = RouteFeatures(Route.from_record(record)).candidates(0, 0, np.arange(1, 20))
    record["route_score"] = "Low"
    record["stops"]["1"]["scan_status"] = "DELIVERED"
    after = RouteFeatures(Route.from_record(record)).candidates(0, 0, np.arange(1, 20))
    np.testing.assert_array_equal(before, after)


def test_rejects_bad_ids_ranks_and_duplicate_keys(tmp_path):
    with pytest.raises(ValueError, match="IDs differ"):
        list(selected_routes({"route": sample()}, {}))
    with pytest.raises(ValueError, match="ranks"):
        Route.from_record(sample()).reference({"A": 0})
    path = tmp_path / "duplicate.json"
    path.write_text('{"same": 1, "same": 2}')
    with pytest.raises(ValueError, match="Duplicate"):
        read_json(path)


def test_reviewed_bundle_contains_only_valid_example_routes():
    path = Path(__file__).resolve().parents[1] / "models/us_routing/research.json"
    bundle = read_json(path)
    assert bundle["schema_version"] == 1
    assert len(bundle["examples"]) == 5
    for example in bundle["examples"]:
        for order in example["sequences"].values():
            assert order[0] == 0
            assert sorted(order) == list(range(len(example["stops"])))
