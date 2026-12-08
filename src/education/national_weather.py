"""Read the official national NWS active alert feed and match published boundaries."""

import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from src.education.advisories import NWS_API, NWS_SOURCE, open_nws, read_nws, timestamp

ACTIVE_URL = f"{NWS_API}/alerts/active"
MAX_PAGES = 12
ZONE = re.compile(r"/zones/(forecast|county)/([A-Z]{2}[ZC][0-9]{3})")
HAZARDS = (
    ("Tornado", r"tornado", (181, 27, 43)),
    ("Thunderstorms", r"thunderstorm|severe weather", (224, 115, 32)),
    ("Winter storms", r"winter storm|blizzard", (97, 67, 164)),
    ("Snow and ice", r"snow|winter weather|ice|freez|frost|cold", (56, 125, 186)),
    ("Flooding", r"flood", (11, 112, 71)),
    ("High winds", r"wind|gale|dust storm", (139, 97, 54)),
    ("Tropical weather", r"tropical|hurricane|storm surge", (174, 47, 118)),
    ("Other hazards", r"", (94, 108, 116)),
)
SEVERITY = {"Extreme": 4, "Severe": 3, "Moderate": 2, "Minor": 1}


def official_url(url, paths):
    target = urlsplit(url)
    return ((target.scheme, target.netloc) == ("https", "api.weather.gov")
            and paths(target.path) and not target.fragment)


def alert_record(feature, now):
    props = feature["properties"]
    issued = timestamp(props["sent"])
    expires = timestamp(props["expires"])
    if props.get("ends"):
        expires = min(expires, timestamp(props["ends"]))
    identifier = props.get("@id") or feature.get("id")
    event, area, message = (props[key] for key in ("event", "areaDesc", "messageType"))
    if not all(isinstance(value, str) and value for value in (identifier, event, area, message)):
        raise ValueError("NWS alert is missing its event, area or identifier.")
    if props["status"] != "Actual" or issued > now or expires <= now:
        return None
    references = [item["identifier"] for item in props.get("references", ())
                  if isinstance(item, dict) and isinstance(item.get("identifier"), str)]
    geometry = feature.get("geometry")
    if (not isinstance(geometry, dict) or geometry.get("type") not in ("Polygon", "MultiPolygon")
            or not isinstance(geometry.get("coordinates"), list) or not geometry["coordinates"]):
        geometry = None
    return {
        "id": props.get("id") or identifier, "event": event, "area": area,
        "description": str(props.get("description") or ""), "severity": str(props.get("severity") or "Unknown"),
        "status": props["status"], "message": message, "issued": issued, "expires": expires,
        "geometry": geometry, "zones": tuple(zone for zone in props.get("affectedZones", ()) if isinstance(zone, str)),
        "references": references,
        "source": identifier if official_url(identifier, lambda path: path.startswith("/alerts/")) else NWS_SOURCE,
    }


def national_alerts(*, opener=open_nws, now=None):
    """Follow a same-feed pagination URL and identify incomplete snapshots."""
    now = now or datetime.now(timezone.utc)
    url, visited, by_id = ACTIVE_URL, set(), {}
    incomplete = False
    for _ in range(MAX_PAGES):
        if url in visited or not official_url(url, lambda path: path in ("/alerts/active", "/alerts")):
            incomplete = True
            break
        visited.add(url)
        try:
            page = read_nws(url, opener, max_bytes=16_000_000)
            features = page["features"]
            if not isinstance(features, list):
                raise ValueError("Invalid NWS alert collection.")
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            if len(visited) == 1:
                raise ValueError("National NWS alerts unavailable.") from None
            incomplete = True
            break
        for feature in features:
            try:
                row = alert_record(feature, now)
                if row and (row["id"] not in by_id or row["issued"] > by_id[row["id"]]["issued"]):
                    by_id[row["id"]] = row
            except (AttributeError, KeyError, TypeError, ValueError):
                incomplete = True
        pagination = page.get("pagination") or {}
        next_url = pagination.get("next") if isinstance(pagination, dict) else False
        if next_url is None:
            break
        if not isinstance(next_url, str) or not next_url:
            incomplete = True
            break
        url = urljoin(url, next_url)
    else:
        incomplete = True

    superseded = {key for row in by_id.values() if row["message"] in ("Update", "Cancel")
                  for key in row["references"] if key != row["id"] and key in by_id
                  and by_id[key]["issued"] <= row["issued"]}
    active = [row for key, row in by_id.items() if key not in superseded and row["message"] != "Cancel"]
    active.sort(key=lambda row: (SEVERITY.get(row["severity"], 0), row["issued"]), reverse=True)
    return {"alerts": active, "retrieved": now, "incomplete": incomplete}


def alert_features(alerts, zone_boundaries):
    """Use official CAP polygons first, then official county or public forecast-zone boundaries."""
    features, unplaced = [], []
    for index in reversed(range(len(alerts))):
        row = alerts[index]
        fill = next(color for _, pattern, color in HAZARDS if re.search(pattern, row["event"], re.I))
        geometries, unresolved = [], False
        if row["geometry"]:
            geometries.append(row["geometry"])
        else:
            for url in sorted(set(row["zones"])):
                target = urlsplit(url)
                match = ZONE.fullmatch(target.path) if official_url(url, lambda _: True) else None
                geometry = zone_boundaries.get("/".join(match.groups())) if match else None
                if geometry:
                    geometries.append(geometry)
                else:
                    unresolved = True
        if not geometries or unresolved:
            unplaced.append(index)
        for geometry in geometries:
            features.append({"type": "Feature", "geometry": geometry, "properties": {
                "tooltip": f"{row['event']} · {row['severity']}", "alert_id": row["id"],
                "fill": [*fill, 50 + SEVERITY.get(row["severity"], 0) * 12], "line": [*fill, 230],
            }})
    return {"type": "FeatureCollection", "features": features}, unplaced
