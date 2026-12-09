from dataclasses import replace
from io import BytesIO
import json
from urllib.error import HTTPError

import pytest

from scripts.build_carrier_route_facilities import build, deduplicate
from scripts.cache_carrier_route_roads import read_route
from src.education.carrier_routes import (
    Facility, SERVICES, estimate_route, facility_catalog, mainland, miles_between, road_catalog, route_key,
)
from src.education.public_data import REFERENCES, census_points


def center(zip_code):
    return tuple(reversed(census_points()[zip_code]))


def facility(identifier, position, *, role="regional sorting hub", carrier="UPS", air=False):
    return Facility(identifier, carrier, identifier, role, position, True, air,
                    "Example city", "CA", "https://example.com/facility")


def test_built_data_matches_reviewed_snapshot_and_has_public_provenance():
    snapshot = json.loads((REFERENCES / "carrier_route_facilities_v1.json").read_text())
    assert build() == snapshot
    assert set(snapshot["coverage"]) == {"USPS", "UPS", "FEDEX"}
    for row in snapshot["facilities"]:
        assert mainland(row["coordinates"])
        assert row["source_url"].startswith("https://")
        assert row["operational_status"] == "unverified"
        assert row["retrieved_date"] and row["coordinate_source_url"]
        assert row["street_address"] and row["zip"]
        assert row["air"] == (row["role"] == "air gateway")


def test_deduplicates_source_ids_addresses_and_nearby_same_carrier_points():
    example = {"id": "a", "carrier": "UPS", "state": "CA", "city": "Example", "zip": "01234",
               "name": "Site", "street_address": "19 N Main St", "coordinates": [-115, 34]}
    duplicates = [example | {"coordinates": [-110, 35]},
                  example | {"id": "b", "street_address": "19 North Main Street", "coordinates": [-110, 35]},
                  example | {"id": "c", "street_address": "Different name", "coordinates": [-115.001, 34]}]
    other_carrier = example | {"id": "d", "carrier": "USPS"}
    assert deduplicate([example, *duplicates, other_carrier]) == [example, other_carrier]


@pytest.mark.parametrize("start,end,same_zip", [
    (None, (-104, 38), False), ((float("nan"), 42), (-100, 40), False),
    ((-118, 94), (-104, 38), False), ((-150, 62), (-104, 38), False),
    ((-118, 34), (-118, 34), True),
])
def test_no_route_for_missing_invalid_same_zip_or_out_of_scope_coordinates(start, end, same_zip):
    route = estimate_route(start, end, ("UPS", "GROUND"), (), {}, same_zip=same_zip)
    assert not route.facilities and not route.legs


def test_short_and_rural_routes_fall_back_without_forcing_hubs():
    local = (facility("first", (-118.01, 34.01)), facility("last", (-118.2, 34.3)))
    service = ("UPS", "GROUND")
    route = estimate_route((-118, 34), (-118.21, 34.31), service, local, {})
    assert not route.facilities
    assert route.legs[0].kind == "schematic"
    assert "Local trip" in route.note
    route = estimate_route(center("99403"), center("59501"), service, local, {})
    assert not route.facilities and route.legs[0].kind == "schematic"
    assert "No eligible facility pair" in route.note


def test_rejects_wrong_carrier_sparse_facilities_and_disproportionate_detours():
    start, end = (-118, 35), (-113.5, 35)
    first, last = facility("first", (-118.02, 35.01)), facility("last", (-113.6, 35))
    detour = (replace(first, position=(-118, 36.1)), replace(last, position=(-113.5, 33.9)))
    for sites in ((), (first,), (first, replace(last, carrier="FEDEX")), detour):
        route = estimate_route(start, end, ("UPS", "GROUND"), sites, {})
        assert not route.facilities
        assert route.legs[0].points == (start, end)
    assert not estimate_route(start, end, ("UNSUPPORTED", "GROUND"), (first, last), {}).facilities
    assert estimate_route(start, end, ("UPS", "GROUND"), (first, last), {}).facilities == (first, last)


def test_medium_and_cross_country_routes_are_deterministic_and_carrier_specific():
    _, facilities = facility_catalog()
    medium = estimate_route(center("77002"), center("75201"), ("UPS", "GROUND"), facilities, {})
    assert len(medium.facilities) == 2
    start, end = center("10001"), center("90001")
    routes = [estimate_route(start, end, (carrier, service), facilities, {})
              for carrier, service in SERVICES if not SERVICES[carrier, service]]
    assert len({route.facilities for route in routes}) == 3
    for route in routes:
        assert len(route.facilities) == 3
        points = route.legs[0].points
        assert sum(miles_between(a, b) for a, b in zip(points, points[1:])) <= miles_between(start, end) * 1.16
        carrier = route.facilities[0].carrier
        service = next(service for service, air in SERVICES.items() if service[0] == carrier and not air)
        assert route == estimate_route(start, end, service, tuple(reversed(facilities)), {})


def test_all_six_demo_services_and_surface_only_switch():
    _, facilities = facility_catalog()
    start, end = center("90210"), center("80202")
    for service, expedited in SERVICES.items():
        route = estimate_route(start, end, service, facilities, road_catalog())
        assert all(facility.carrier == service[0] for facility in route.facilities)
        assert len(route.facilities) >= 2
        if expedited and service[0] != "USPS":
            assert [leg.kind for leg in route.legs] == ["road", "air", "road"]
            assert all(facility.air for facility in route.facilities)
            assert route.legs[1].miles is None
        else:
            assert route.legs[0].kind == "road"
        surface = estimate_route(start, end, service, facilities, road_catalog(), surface_only=True)
        assert surface.legs[0].kind == "road" and surface.legs[0].miles > 950


def test_offline_cache_retrieval_and_uncached_fallback():
    start, end = center("90210"), center("80202")
    _, facilities = facility_catalog()
    service = ("UPS", "GROUND")
    uncached = estimate_route(start, end, service, facilities, {})
    forward = estimate_route(start, end, service, facilities, road_catalog())
    reverse = estimate_route(end, start, service, facilities, road_catalog())
    assert forward.legs[0].kind == "road"
    assert reverse.legs[0].kind == "schematic"
    assert uncached.legs[0].kind == "schematic" and uncached.legs[0].miles is None
    assert route_key(uncached.legs[0].points) in road_catalog()


class MockResponse(BytesIO):
    def __init__(self, url, payload):
        super().__init__(json.dumps(payload).encode())
        self.url = url

    def geturl(self):
        return self.url


@pytest.mark.parametrize("failure", [
    "timeout", "HTTP 429", "wrong_waypoint", "bad_distance", "bad_shape", "redirect",
])
def test_invalid_or_unavailable_remote_geometry_is_never_cached(failure):
    start, middle, end = (-110.0, 38.0), (-109.0, 38.0), (-108.0, 38.0)
    coordinates = (start, middle, end)
    payload = {"code": "Ok", "routes": [{
        "distance": miles_between(start, end) * 1609.344,
        "geometry": {"type": "LineString", "coordinates": coordinates},
    }]}
    if failure == "wrong_waypoint":
        payload["routes"][0]["geometry"]["coordinates"] = (start, (-109, 39), end)
    if failure == "bad_distance":
        payload["routes"][0]["distance"] = "175"
    if failure == "bad_shape":
        payload["routes"] = [{}]

    def open_fixture(request, timeout):
        assert timeout == 8
        assert request.full_url.startswith("https://routing.openstreetmap.de/")
        assert route_key(coordinates) in request.full_url
        if failure == "timeout":
            raise TimeoutError
        if failure == "HTTP 429":
            raise HTTPError(request.full_url, 429, "fixture", {}, None)
        url = "https://example.com/" if failure == "redirect" else request.full_url
        return MockResponse(url, payload)

    assert read_route(coordinates, opener=open_fixture) is None
