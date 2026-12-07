"""Generate fully synthetic domestic parcel scenarios with reproducible outcomes."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt
from uuid import UUID

import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

from src.education.public_data import shipping_reference
from src.us_prediction.train import features

# Rounded reference points for state capitals. Distances are spatial proxies.
LOCATIONS = {
    "AZ": (33.45, -112.07), "CA": (38.58, -121.49), "CO": (39.74, -104.99),
    "FL": (30.44, -84.28), "GA": (33.75, -84.39), "IL": (39.80, -89.65),
    "MA": (42.36, -71.06), "NC": (35.78, -78.64), "NY": (42.65, -73.76),
    "OH": (39.96, -83.00), "TX": (30.27, -97.74), "WA": (47.04, -122.90),
}
# Service codes are shared with the ingestion allowlist. Business-day bases are hypothetical.
SERVICE_DAYS = {
    ("USPS", "GROUND_ADVANTAGE"): (2, 1.10), ("USPS", "PRIORITY_MAIL"): (1, 0.75),
    ("UPS", "GROUND"): (2, 1.05), ("UPS", "2ND_DAY_AIR"): (2, 0.0),
    ("FEDEX", "GROUND"): (2, 1.05), ("FEDEX", "2DAY"): (2, 0.0),
}
WEATHER = {
    "Clear": 0.0, "Snowstorm": 1.25, "Heavy rain": 0.65,
    "Extreme temperatures": 0.55, "Strong winds": 0.8, "Severe regional disruption": 2.1,
}
PERIODS = (2022, 2023, 2024, 2025)
WEATHER_COLUMNS = tuple(f"weather_{index}" for index in range(len(WEATHER)))


@dataclass(frozen=True)
class SimulationConfig:
    seed: int = 4219
    rows_per_period: int = 4000
    weather_scale: float = 1.0
    disruption_probability: float = 0.09
    fixed_slowdown_days: float = 0.0
    unresolved_probability: float = 0.04
    public_profile: bool = False

    def __post_init__(self):
        if self.rows_per_period < 1 or self.seed < 0:
            raise ValueError("Specify a positive row count and a nonnegative seed.")
        if not 0 <= self.disruption_probability <= 1 or not 0 <= self.unresolved_probability <= 1:
            raise ValueError("Simulation probabilities must be between zero and one.")
        if not np.isfinite([self.weather_scale, self.fixed_slowdown_days]).all():
            raise ValueError("Simulation delays must be finite.")
        if self.weather_scale < 0 or self.fixed_slowdown_days < 0:
            raise ValueError("Simulation delays must be nonnegative.")


@lru_cache(maxsize=16)
def holidays(year):
    dates = USFederalHolidayCalendar().holidays(f"{year - 1}-12-20", f"{year + 1}-01-10")
    return frozenset(d.date() for d in dates)


@lru_cache(maxsize=256)
def distance_miles(origin, destination):
    if origin == destination:
        return 60.0
    lat1, lon1 = map(radians, LOCATIONS[origin])
    lat2, lon2 = map(radians, LOCATIONS[destination])
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return round(3959 * 2 * asin(sqrt(a)) * 1.18, 1)


def holiday_pressure(day):
    nearby = any(day + timedelta(days=offset) in holidays(day.year) for offset in range(-2, 3))
    peak = (day.month == 11 and day.day >= 20) or day.month == 12
    return int(nearby) + int(peak)


def service_day(day, carrier):
    return day.weekday() < (6 if carrier == "USPS" else 5) and day not in holidays(day.year)


def add_service_days(day, carrier, days):
    while days:
        day += timedelta(days=1)
        if service_day(day, carrier):
            days -= 1
    return day


def planned_transit(carrier, service, origin, destination, public_profile=False):
    distance = distance_miles(origin, destination)
    window = (shipping_reference()["service_windows"].get(f"{carrier}/{service}")
              if public_profile else None)
    if window:
        first, last = window["days"]
        return first + (last - first) * min(distance / 2800, 1)
    base, per_band = SERVICE_DAYS[carrier, service]
    return base + per_band * min(distance, 2800) / 1000


def scenario(carrier, service, origin, destination, day, weight_oz, dimensions, *, public_profile=False):
    """Build the information available at simulated carrier acceptance."""
    if (carrier, service) not in SERVICE_DAYS or origin not in LOCATIONS or destination not in LOCATIONS:
        raise ValueError("Choose a carrier service and two states supported by the lab.")
    if day.year not in PERIODS or day > date(day.year, 12, 15) or not service_day(day, carrier):
        raise ValueError("Choose a supported simulated service date between January 1 and December 15.")
    if len(dimensions) != 3 or not 4 <= weight_oz <= 320 or any(not 4 <= d <= 24 for d in dimensions):
        raise ValueError("Use 4–320 oz and three dimensions of 4–24 inches.")
    accepted = datetime.combine(day, time(16), timezone.utc)
    planned = planned_transit(carrier, service, origin, destination, public_profile)
    base = SERVICE_DAYS[carrier, service][0]
    planned_days = round(planned) if public_profile else base + round(planned - base)
    promised = datetime.combine(add_service_days(day, carrier, planned_days), time(23), timezone.utc)
    return {
        "origin_country": "US", "destination_country": "US",
        "origin_region": origin, "destination_region": destination,
        "carrier": carrier, "service": service,
        "accepted_at": accepted, "promised_at": promised,
        "promise_recorded_at": accepted - timedelta(minutes=30),
        "weight_oz": weight_oz, **dict(zip(("length_in", "width_in", "height_in"), dimensions)),
    }


def draw_weather(rng, day, endpoints=()):
    weights = [0.63, 0.10 if day.month in (12, 1, 2, 3) else 0.015,
               0.10, 0.08 if day.month in (6, 7, 8) else 0.04, 0.095, 0.035]
    probabilities = np.array(weights) / sum(weights)
    if endpoints:
        storms = shipping_reference()["storm_onset_fraction"]
        observed = [storms.get(state, {}).get(str(day.month), {}) for state in endpoints]
        signals = np.array([max(rows.get(name, 0) for rows in observed) for name in tuple(WEATHER)[1:]])
        if signals.sum() > 0.55:
            signals *= 0.55 / signals.sum()
        observed_mix = np.r_[1 - signals.sum(), signals]
        probabilities = 0.55 * probabilities + 0.45 * observed_mix
    return rng.choice(tuple(WEATHER), p=probabilities)


def generate(config, years=PERIODS):
    """Return canonical shipment records and separately keyed scenario weather."""
    rng = np.random.default_rng(config.seed)
    rows, exposure = [], {}
    states = tuple(LOCATIONS)
    services = tuple(SERVICE_DAYS)
    for year in years:
        first = date(year, 1, 1)
        for _ in range(config.rows_per_period):
            carrier, service = services[rng.integers(len(services))]
            while True:
                day = first + timedelta(days=int(rng.integers((date(year, 12, 15) - first).days + 1)))
                if service_day(day, carrier):
                    break
            origin, destination = rng.choice(states, 2)
            weight = round(float(np.clip(rng.lognormal(3.7, 0.9), 4, 320)), 1)
            dimensions = tuple(np.clip(rng.triangular(4, 8, 24, size=3), 4, 24).round(1))
            row = scenario(carrier, service, origin, destination, day, weight, dimensions,
                           public_profile=config.public_profile)
            weather = draw_weather(rng, day, (origin, destination) if config.public_profile else ())
            planned = planned_transit(carrier, service, origin, destination, config.public_profile)
            actual_days = (
                planned - 0.65
                + 0.42 * holiday_pressure(day)
                + 0.45 * (weight > 100 or np.prod(dimensions) > 4200)
                + config.weather_scale * WEATHER[weather]
                + config.fixed_slowdown_days
                + rng.normal(0, 0.64)
            )
            disrupted = rng.random() < config.disruption_probability
            actual_days += rng.gamma(2.0, 0.65) if disrupted else 0
            delivery_day = add_service_days(day, carrier, max(1, round(actual_days)))
            delivered = datetime.combine(delivery_day, time(16), timezone.utc) + timedelta(
                hours=int(rng.integers(0, 7)),
            )
            unresolved = rng.random()
            if unresolved < config.unresolved_probability:
                status = "censored" if unresolved < config.unresolved_probability * 0.75 else "undelivered"
                observed = row["accepted_at"] + timedelta(days=12)
                delivered = None
            else:
                status = "delivered"
                observed = delivered + timedelta(hours=2)
            identifier = str(UUID(bytes=rng.bytes(16), version=4))
            rows.append(dict(row, shipment_id=identifier, delivered_at=delivered,
                             observed_at=observed, status=status))
            exposure[identifier] = weather
    return pd.DataFrame(rows), pd.Series(exposure, name="synthetic_weather")


def scenario_features(frame, objective, exposure=None):
    """Extend the real feature builder with inputs available in the synthetic scenario."""
    result = features(frame, objective)
    result["distance_miles"] = [
        distance_miles(origin, destination)
        for origin, destination in zip(frame.origin_region, frame.destination_region)
    ]
    result["holiday_pressure"] = [holiday_pressure(day) for day in frame.accepted_at.dt.date]
    result["planned_calendar_days"] = (frame.promised_at - frame.accepted_at).dt.total_seconds() / 86400
    if exposure is not None:
        weather = frame.shipment_id.map(exposure) if "shipment_id" in frame else exposure
        if not weather.isin(WEATHER).all():
            raise ValueError("Each simulation row requires a recognized weather scenario.")
        for level, column in zip(WEATHER, WEATHER_COLUMNS):
            result[column] = weather.eq(level).astype(int).to_numpy()
    return result

def predictions(trained, x, objective):
    model, calibrator, _ = trained
    if objective == "delay":
        return calibrator.predict_proba(model.decision_function(x).reshape(-1, 1))[:, 1]
    return np.maximum(0, model.predict(x))
