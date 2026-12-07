"""Live official NWS alerts and a link-only USPS advisory source."""

import json
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from src.education.geography import FIPS

USPS_SOURCE = "https://about.usps.com/newsroom/service-alerts/"
USPS_INDUSTRY_NOTICES = "https://postalpro.usps.com/node/6448"
NWS_SOURCE = "https://www.weather.gov/alerts"
NWS_API = "https://api.weather.gov"


def read_nws(url, opener, timeout=4):
    request = Request(url, headers={
        "Accept": "application/geo+json", "User-Agent": "RouteWiseAI (github.com/sixteenamd/RouteWise-AI)",
    })
    with opener(request, timeout=timeout) as result:
        raw = result.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError("The weather response exceeded the size limit.")
    return json.loads(raw)


def timestamp(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Alert timezone missing.")
    return result


def fetch_alerts(state, *, opener=urlopen, now=None):
    if state not in FIPS.values():
        raise ValueError("Choose a supported state for weather alerts.")
    now = now or datetime.now(timezone.utc)
    alerts = read_nws(f"{NWS_API}/alerts/active?area={state}", opener, timeout=5).get("features")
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


def fetch_forecast(point, *, opener=urlopen, now=None):
    """Read a public forecast for a Census ZCTA representative point."""
    lat, lon = point
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise ValueError("Invalid weather reference point.")
    now = now or datetime.now(timezone.utc)
    metadata = read_nws(f"{NWS_API}/points/{lat:.3f},{lon:.3f}", opener)
    url = metadata["properties"]["forecast"]
    target = urlsplit(url)
    if (target.scheme, target.netloc) != ("https", "api.weather.gov") or (
        not target.path.startswith("/gridpoints/") or not target.path.endswith("/forecast")
        or target.query or target.fragment
    ):
        raise ValueError("Unrecognized NWS forecast endpoint.")
    forecast = read_nws(url, opener)["properties"]
    periods = []
    for period in forecast.get("periods", ()):
        try:
            start, end = timestamp(period["startTime"]), timestamp(period["endTime"])
            if end <= now or end <= start:
                continue
            precip = (period.get("probabilityOfPrecipitation") or {}).get("value")
            precip = precip if isinstance(precip, (int, float)) and 0 <= precip <= 100 else None
            periods.append({
                "date": start.date().isoformat(), "until": end.isoformat(),
                "period": str(period["name"])[:80], "summary": str(period["shortForecast"])[:160],
                "precip": precip, "temperature": period.get("temperature"),
                "unit": period.get("temperatureUnit"), "wind": str(period.get("windSpeed") or "")[:60],
            })
        except (KeyError, AttributeError, TypeError, ValueError):
            continue
    if not periods:
        raise ValueError("No usable forecast periods.")
    return {"periods": periods, "retrieved": now.isoformat(), "source": url}


def shipping_forecast(snapshot, shipping_day):
    if not snapshot:
        return []
    day = shipping_day.isoformat()
    periods = snapshot["periods"]
    # A current overnight period can overlap the requested local date.
    return [period for period in periods if period["date"] <= day <= period["until"][:10]
            and (period["date"] == day or period["until"][11:16] != "00:00")]


def weather_signals(period):
    """Flag readable forecast signals without estimating parcel impacts."""
    signals = []
    if re.search(r"\b(?:snow|blizzard|flurries)\b", period["summary"], re.IGNORECASE):
        signals.append("Snow mentioned")
    winds = [int(value) for value in re.findall(r"\d+", period["wind"])] if "mph" in period["wind"] else []
    if winds and max(winds) >= 30:
        signals.append("Forecast wind reaches 30 mph")
    value = period["temperature"]
    if isinstance(value, (int, float)) and period["unit"] == "F":
        if value <= 32:
            signals.append("Period temperature at or below freezing")
        elif value >= 100:
            signals.append("Period temperature of 100°F or higher")
    return signals


def fresh(snapshot, now=None):
    if not snapshot:
        return False
    now = now or datetime.now(timezone.utc)
    return 0 <= (now - timestamp(snapshot["retrieved"])).total_seconds() <= 600



def active_items(snapshot, now=None):
    now = now or datetime.now(timezone.utc)
    return [row for row in snapshot["alerts"] if timestamp(row["expires"]) > now]
