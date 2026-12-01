"""Pre-departure stop-sequence inference using public route geometry."""

from dataclasses import dataclass

import numpy as np

METHODS = ("nearest", "zone_aware", "learned")
METROS = {"DAU": "Austin", "DBO": "Boston", "DCH": "Chicago",
          "DLA": "Los Angeles", "DSE": "Seattle"}


@dataclass(frozen=True)
class Route:
    stops: tuple
    xy: np.ndarray
    zones: tuple
    date: str
    metro: str

    @classmethod
    def from_record(cls, record):
        rows = record["stops"]
        depot, = (key for key, stop in rows.items() if stop["type"] == "Station")
        if any(stop["type"] not in ("Station", "Dropoff") for stop in rows.values()):
            raise ValueError("Unexpected stop type.")
        keys = (depot, *sorted(set(rows) - {depot}))
        if len(keys) < 2:
            raise ValueError("A route needs a delivery stop.")
        latitude, longitude = np.array([(rows[key]["lat"], rows[key]["lng"]) for key in keys]).T
        xy = np.column_stack((
            (longitude - longitude[0]) * np.cos(np.radians(latitude[0])) * 111.32,
            (latitude - latitude[0]) * 111.32,
        ))
        if not np.isfinite(xy).all():
            raise ValueError("Nonfinite stop coordinate.")
        return cls(keys, xy, tuple(rows[key].get("zone_id") or "" for key in keys),
                   record["date_YYYY_MM_DD"], METROS[record["station_code"][:3]])

    def reference(self, ranks):
        if set(ranks) != set(self.stops) or set(ranks.values()) != set(range(len(self.stops))):
            raise ValueError("Observed stop ranks do not match the route.")
        observed = sorted(range(len(self.stops)), key=lambda index: ranks[self.stops[index]])
        if observed[0] != 0:
            raise ValueError("Observed route does not start at the depot.")
        return observed


class RouteFeatures:
    def __init__(self, route):
        self.xy = route.xy
        self.dist = np.linalg.norm(self.xy[:, None] - self.xy, axis=2)
        zones = np.asarray(route.zones)
        self.same_zone = (zones[:, None] == zones) & (zones != "")
        self.center = self.xy[1:].mean(axis=0)

    def candidates(self, current, previous, remaining):
        distance = self.dist[current, remaining]
        delta = self.xy[remaining] - self.xy[current]
        heading = self.xy[current] - self.xy[previous]
        cosine = (delta @ heading) / np.maximum(distance * np.linalg.norm(heading), 1e-9)
        same = self.same_zone[current, remaining]
        local = self.same_zone[np.ix_(remaining, remaining)].sum(axis=1)
        depot_distance = self.dist[0, remaining]
        starting = current == previous == 0
        return np.column_stack((
            np.log1p(distance), distance / (distance.min() + 0.05),
            same, np.log1p(local), cosine, np.log1p(depot_distance),
            np.log1p(np.linalg.norm(self.xy[remaining] - self.center, axis=1)),
            starting * np.log1p(depot_distance),
            starting * np.log1p(np.linalg.norm(self.xy[remaining] - self.center, axis=1)),
        ))


def sequence(route, method, weights=None, features=None):
    features = features or RouteFeatures(route)
    remaining = np.arange(1, len(route.stops))
    order = [0]
    while remaining.size:
        current = order[-1]
        distance = features.dist[current, remaining]
        if method == "nearest":
            choice = np.argmin(distance)
        elif method == "zone_aware":
            same = features.same_zone[current, remaining]
            choice = np.argmin(np.where(same | ~same.any(), distance, np.inf))
        elif method == "learned":
            previous = order[-2] if len(order) > 1 else 0
            choice = np.argmax(features.candidates(current, previous, remaining) @ weights)
        else:
            raise ValueError(f"Unknown method: {method}")
        order.append(int(remaining[choice]))
        remaining = np.delete(remaining, choice)
    return order
