"""Live official NWS alerts and a link-only USPS advisory source."""

import json
from datetime import datetime, timezone
from urllib.request import Request, urlopen

from src.us_simulation.simulator import LOCATIONS

USPS_SOURCE = "https://about.usps.com/newsroom/service-alerts/"
USPS_INDUSTRY_NOTICES = "https://postalpro.usps.com/node/6448"
NWS_SOURCE = "https://www.weather.gov/alerts"


def timestamp(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Alert timezone missing.")
    return result


def fetch_alerts(state, *, opener=urlopen, now=None):
    if state not in LOCATIONS:
        raise ValueError("Choose a supported state for weather alerts.")
    request = Request(f"https://api.weather.gov/alerts/active?area={state}", headers={
        "Accept": "application/geo+json", "User-Agent": "RouteWiseAI (github.com/sixteenamd/RouteWise-AI)",
    })
    now = now or datetime.now(timezone.utc)
    with opener(request, timeout=5) as result:
        raw = result.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError("The weather alert response exceeded the size limit.")
    alerts = json.loads(raw).get("features")
    if not isinstance(alerts, list):
        raise ValueError("Weather response was incomplete.")
    rows = []
    valid_records = 0
    for feature in alerts:
        try:
            item = feature["properties"]
            issued = timestamp(item["sent"])
            expires = timestamp(item["expires"])
            valid_records += 1
            if expires <= now or issued > now:
                continue
            rows.append({
                "event": str(item["event"])[:120], "area": str(item["areaDesc"])[:400],
                "description": str(item["description"])[:2000], "issued": issued.isoformat(),
                "expires": expires.isoformat(), "source": NWS_SOURCE,
            })
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    if alerts and not valid_records:
        raise ValueError("The active alerts could not be verified.")
    return {"state": state, "retrieved": now.isoformat(), "alerts": rows[:6]}


def fresh(snapshot, now=None):
    if not snapshot:
        return False
    now = now or datetime.now(timezone.utc)
    return 0 <= (now - timestamp(snapshot["retrieved"])).total_seconds() <= 600



def active_items(snapshot, now=None):
    now = now or datetime.now(timezone.utc)
    return [row for row in snapshot["alerts"] if timestamp(row["expires"]) > now]
