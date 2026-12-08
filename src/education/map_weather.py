"""Official endpoint alerts and optional, observed NOAA radar for the shipment map."""
import base64
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit
from urllib.request import Request
from xml.etree import ElementTree

from src.education.advisories import NWS_API, NWS_SOURCE, open_nws, read_nws, timestamp

RADAR_URL = "https://opengeo.ncep.noaa.gov/geoserver/conus/conus_bref_qcd/ows"
RADAR_SOURCE = "https://radar.weather.gov/"
RADAR_BOUNDS = (-126, 23, -65, 51)


def point_alerts(point, *, opener=open_nws, now=None):
    now = now or datetime.now(timezone.utc)
    lat, lon = point
    features = read_nws(f"{NWS_API}/alerts/active?point={lat:.3f},{lon:.3f}", opener)["features"]
    if not isinstance(features, list):
        raise ValueError("Invalid NWS alert response.")
    result = []
    for feature in features[:40]:
        try:
            properties = feature["properties"]
            issued, expires = timestamp(properties["sent"]), timestamp(properties["expires"])
            if not issued <= now < expires:
                continue
            geometry = feature.get("geometry")
            if not isinstance(geometry, dict) or geometry.get("type") not in ("Polygon", "MultiPolygon"):
                geometry = None
            identifier = properties.get("@id") or feature.get("id") or ""
            url = urlsplit(identifier)
            source = identifier if (url.scheme, url.netloc) == ("https", "api.weather.gov") and (
                url.path.startswith("/alerts/") and not url.query and not url.fragment
            ) else NWS_SOURCE
            result.append({
                "id": str(properties.get("id") or identifier)[:500], "event": str(properties["event"])[:120],
                "severity": str(properties.get("severity") or "Unknown")[:24],
                "area": str(properties["areaDesc"])[:500], "description": str(properties.get("description") or "")[:1800],
                "issued": issued.isoformat(), "expires": expires.isoformat(), "source": source, "geometry": geometry,
            })
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return result


def read_radar(params, opener):
    request = Request(f"{RADAR_URL}?{urlencode(params)}", headers={"User-Agent": "RouteWiseAI (educational shipment map)"})
    with opener(request, timeout=5) as response:
        body = response.read(1_500_001)
    if len(body) > 1_500_000:
        raise ValueError("Radar response exceeds the size limit.")
    return body


def radar_snapshot(*, opener=open_nws, now=None):
    """Use the WMS-advertised frame timestamp, never an unqualified current image."""
    now = now or datetime.now(timezone.utc)
    common = {"service": "WMS", "version": "1.1.1"}
    body = read_radar(common | {"request": "GetCapabilities"}, opener)
    if b"<!ENTITY" in body.upper():
        raise ValueError("Unexpected radar metadata.")
    try:
        tree = ElementTree.fromstring(body)
        times = [item.get("default") for item in tree.iter()
                 if item.tag.rsplit("}", 1)[-1] in ("Dimension", "Extent")
                 and item.get("name") == "time" and item.get("default")]
        frame = timestamp(times[0]) if times else None
    except (ElementTree.ParseError, ValueError) as error:
        raise ValueError("NOAA radar timestamp unavailable.") from error
    if frame is None or not -timedelta(minutes=2) <= now - frame <= timedelta(minutes=45):
        raise ValueError("NOAA radar is stale or unavailable.")
    image = read_radar(common | {
        "request": "GetMap", "layers": "conus_bref_qcd", "styles": "", "srs": "EPSG:4326",
        "bbox": ",".join(map(str, RADAR_BOUNDS)), "width": 960, "height": 450,
        "format": "image/png", "transparent": "TRUE", "time": frame.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }, opener)
    if not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("NOAA radar image unavailable.")
    return "data:image/png;base64," + base64.b64encode(image).decode("ascii"), frame
