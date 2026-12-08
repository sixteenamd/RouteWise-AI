import json
from datetime import datetime, timezone
from io import BytesIO
from unittest.mock import Mock

import pytest

from src.education.map_weather import point_alerts, radar_snapshot

NOW = datetime(2026, 12, 8, 14, tzinfo=timezone.utc)


def test_nws_point_alerts_filter_expired_and_keep_missing_geometry_separate():
    sample = {"id": "test-id", "properties": {
        "sent": "2026-12-08T12:00:00Z", "expires": "2026-12-08T17:00:00Z",
        "event": "Winter Storm Warning", "severity": "Severe", "areaDesc": "Boulder County",
        "@id": "https://api.weather.gov/alerts/test-id",
    }}
    polygon = {"type": "Polygon", "coordinates": [[[-105, 40], [-106, 40], [-105, 41], [-105, 40]]]}
    features = [sample | {"geometry": polygon}, sample | {"id": "no-geometry"}, sample | {
        "properties": sample["properties"] | {"expires": "2026-12-08T13:00:00Z"},
    }]
    opener = Mock(return_value=BytesIO(json.dumps({"features": features}).encode()))
    result = point_alerts((40, -105), opener=opener, now=NOW)
    assert [alert["geometry"] for alert in result] == [polygon, None]
    assert result[0]["source"] == "https://api.weather.gov/alerts/test-id"


def test_radar_requires_a_recent_frame_timestamp_and_png():
    def capabilities(at):
        return BytesIO(f'<WMS><Dimension name="time" default="{at}"/></WMS>'.encode())

    with pytest.raises(ValueError, match="stale"):
        radar_snapshot(opener=Mock(return_value=capabilities("2026-12-08T12:00:00Z")), now=NOW)
    opener = Mock(side_effect=[capabilities("2026-12-08T13:56:00Z"), BytesIO(b"\x89PNG\r\n\x1a\n")])
    image, frame = radar_snapshot(opener=opener, now=NOW)
    assert image.startswith("data:image/png;base64,")
    assert frame.minute == 56
