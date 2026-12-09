import json
from datetime import datetime, timedelta, timezone
from io import BytesIO

from streamlit.testing.v1 import AppTest

from app_pages.education_route_map import map_zones, radar_layer
from src.education.national_weather import ACTIVE_URL, alert_features, national_alerts

NOW = datetime(2026, 12, 8, 14, tzinfo=timezone.utc)
POLYGON = {"type": "Polygon", "coordinates": [[[-105, 40], [-106, 40], [-105, 41], [-105, 40]]]}
COUNTY = "https://api.weather.gov/zones/county/COC013"
UNSUPPORTED = "https://api.weather.gov/zones/fire/COZ251"
PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a8i8AAAAASUVORK5CYII="


def feature(identifier, geometry=None, **changes):
    return {"id": f"{ACTIVE_URL}/{identifier}", "geometry": geometry, "properties": {
        "id": identifier, "sent": "2026-12-08T13:00:00Z", "expires": "2026-12-08T19:00:00Z",
        "status": "Actual", "messageType": "Alert", "areaDesc": "Example area",
        "severity": "Severe", "event": "Winter Storm Warning", "description": "Official text fixture.",
    } | changes}


def test_pagination_keeps_national_coverage_and_geographic_provenance():
    pages = {
        ACTIVE_URL: {"features": [feature("original", POLYGON), feature("zone", affectedZones=[COUNTY, UNSUPPORTED])],
                     "pagination": {"next": "/alerts/active?cursor=2"}},
        ACTIVE_URL + "?cursor=2": {"features": [
            feature("original", POLYGON), feature("update", POLYGON, messageType="Update",
                                                references=[{"identifier": "original"}], sent="2026-12-08T13:30:00Z"),
            feature("expired", POLYGON, ends="2026-12-08T13:59:00Z"),
            feature("unsupported", affectedZones=[UNSUPPORTED]),
            feature("cancelled", POLYGON), feature("cancel", messageType="Cancel",
                                                   references=[{"identifier": "cancelled"}]),
        ]},
    }
    calls = []

    def opener(request, timeout):
        calls.append(request.full_url)
        return BytesIO(json.dumps(pages[request.full_url]).encode())

    result = national_alerts(opener=opener, now=NOW)
    assert len(calls) == 2
    assert not result["incomplete"]
    rows = result["alerts"]
    assert [row["id"] for row in rows] == ["update", "zone", "unsupported"]
    collection, unplaced = alert_features(rows, map_zones())
    by_id = {item["properties"]["alert_id"]: item["geometry"] for item in collection["features"]}
    assert by_id["update"] == POLYGON
    assert by_id["zone"] == map_zones()["county/COC013"]
    assert set(unplaced) == {1, 2}
    assert "forecast/COZ037" in map_zones()


def test_broken_pagination_does_not_claim_complete_coverage():
    def opener(request, timeout):
        if request.full_url != ACTIVE_URL:
            raise AssertionError("Unrecognized URLs cannot be followed.")
        return BytesIO(json.dumps({"features": [feature("one")],
                                   "pagination": {"next": "https://example.org/alerts/active"}}).encode())

    result = national_alerts(opener=opener, now=NOW)
    assert result["incomplete"] and len(result["alerts"]) == 1


def test_literal_radar_image_is_not_serialized_as_an_accessor():
    spec = json.loads(radar_layer(PNG).to_json())
    assert spec["image"] == PNG


def test_map_route_layers_preserve_weather_and_weather_cards_precede_map(monkeypatch):
    now = datetime.now(timezone.utc)
    record = feature("one", POLYGON, sent=(now - timedelta(minutes=5)).isoformat(),
                     expires=(now + timedelta(hours=2)).isoformat())
    snapshot = national_alerts(opener=lambda *_args, **_kwargs: BytesIO(
        json.dumps({"features": [record]}).encode()
    ), now=now)
    monkeypatch.setattr("app_pages.education_route_map.cached_weather_layers", lambda: (snapshot, (PNG, now)))
    app = AppTest.from_file("../app.py", default_timeout=20).run()
    next(button for button in app.button if button.label == "Analyze My Shipment").click()
    app.run()
    app.switch_page("app_pages/ml_predictions.py").run()
    assert not app.exception
    headings = [item.value for item in app.subheader]
    assert headings.index("Weather & Delivery Outlook") < headings.index("National Weather & Shipment Map")
    assert not {"Map layer", "Map view", "Arrival forecast date"} & {item.label for item in app.selectbox}
    chart, = app.get("deck_gl_json_chart")
    specs = {layer["id"]: layer for layer in json.loads(chart.proto.json)["layers"]}
    assert {"states", "observed-radar", "national-hazards", "zip-pins"} <= specs.keys()
    assert {"shipment-road", "shipment-schematic"} & specs.keys()
    assert specs["observed-radar"]["image"] == PNG

    selected = app.session_state["education_result"]["selected"]
    app.selectbox(key="rw_map_service").select(("UPS", "2ND_DAY_AIR")).run()
    assert not app.exception
    assert app.session_state["education_result"]["selected"] == selected
    app.toggle(key="rw_map_facilities").set_value(False)
    app.toggle(key="rw_map_direct").set_value(True)
    app.run()
    chart, = app.get("deck_gl_json_chart")
    specs = {layer["id"]: layer for layer in json.loads(chart.proto.json)["layers"]}
    assert "direct-comparison" in specs and "carrier-facilities" not in specs
    assert {"national-hazards", "observed-radar"} <= specs.keys()
