"""Live official NWS alerts and a link-only USPS advisory source."""

import json
import re
import ssl
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

import certifi

from src.education.geography import FIPS

USPS_SOURCE = "https://about.usps.com/newsroom/service-alerts/"
USPS_INDUSTRY_NOTICES = "https://postalpro.usps.com/node/6448"
NWS_SOURCE = "https://www.weather.gov/alerts"
NWS_API = "https://api.weather.gov"


@lru_cache(maxsize=1)
def nws_tls_context():
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


def open_nws(request, timeout):
    return urlopen(request, timeout=timeout, context=nws_tls_context())


def read_nws(url, opener, timeout=4, max_bytes=4_000_000):
    request = Request(url, headers={
        "Accept": "application/geo+json", "User-Agent": "RouteWiseAI (github.com/sixteenamd/RouteWise-AI)",
    })
    with opener(request, timeout=timeout) as result:
        raw = result.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("The weather response exceeded the size limit.")
    return json.loads(raw)


def timestamp(value):
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Alert timezone missing.")
    return result


def fetch_alerts(state, *, opener=open_nws, now=None):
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


def fetch_forecast(point, *, opener=open_nws, now=None):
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
                "detail": str(period.get("detailedForecast") or "")[:2000],
                "precip": precip, "temperature": period.get("temperature"),
                "unit": period.get("temperatureUnit"), "wind": str(period.get("windSpeed") or "")[:60],
            })
        except (KeyError, AttributeError, TypeError, ValueError):
            continue
    if not periods:
        raise ValueError("No usable forecast periods.")
    return {"periods": periods, "retrieved": now.isoformat(), "source": url}


def fetch_observation(point, *, opener=open_nws, now=None):
    """Use a recent report from one of the ZIP area’s first three NWS stations."""
    now = now or datetime.now(timezone.utc)
    lat, lon = point
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise ValueError("Invalid weather reference point.")
    stations = read_nws(f"{NWS_API}/points/{lat:.3f},{lon:.3f}/stations", opener)
    for feature in stations.get("features", [])[:3]:
        try:
            station = feature["properties"]
            code = station["stationIdentifier"]
            if not re.fullmatch(r"[A-Za-z0-9_-]+", code):
                continue
            url = f"{NWS_API}/stations/{code}/observations/latest"
            report = read_nws(url, opener)["properties"]
            observed = timestamp(report["timestamp"])
            if not timedelta() <= now - observed <= timedelta(hours=3):
                continue
            temp = report.get("temperature") or {}
            fahrenheit = None
            if temp.get("unitCode") == "wmoUnit:degC" and isinstance(temp.get("value"), (int, float)):
                fahrenheit = round(temp["value"] * 9 / 5 + 32)
            summary = (report.get("textDescription") or "").strip()
            if fahrenheit is not None or summary:
                return {"observed": observed, "temp": fahrenheit, "summary": summary,
                        "station": station.get("name") or code, "source": url}
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            continue
    raise ValueError("No recent station reading available.")


def shipping_forecast(snapshot, shipping_day):
    if not snapshot:
        return []
    day = shipping_day.isoformat()
    periods = snapshot["periods"]
    # A current overnight period can overlap the requested local date.
    return [period for period in periods if period["date"] <= day <= period["until"][:10]
            and (period["date"] == day or period["until"][11:16] != "00:00")]


WET_FORECAST = re.compile(
    r"\b(?:rain(?:y|fall|storms?)?|showers?|snow(?:y|fall|storms?)?|flurries|drizzle|sleet|hail|"
    r"thunderstorms?|t-storms?|blizzard|freezing spray|wintry mix|ice pellets?)\b", re.I)
WIND_GUST = re.compile(r"\bgusts?\s+(?:(?:as high as|up to|to|around|near|of)\s+)?"
                       r"(?:\d+\s*(?:to|-)\s*)?(\d+)\s*mph\b", re.I)
STRONG_WIND_MPH = 30


def daily_destination_forecast(periods):
    """Pair each NWS daytime period with the night starting on the same local date."""
    by_date = {}
    for period in periods:
        by_date.setdefault(period["date"], []).append(period)

    sky = {"sunny": 0, "clear": 0, "mostly sunny": 1, "mostly clear": 1,
           "partly sunny": 2, "partly cloudy": 2, "mostly cloudy": 3, "cloudy": 4}
    sky_labels = ["Clear skies", "Mostly clear", "Partly cloudy", "Mostly cloudy", "Cloudy"]

    def average(values, unit):
        return f"{sum(values) / len(values):.0f}{unit}" if values else "unknown"

    rows = []
    for day, group in sorted(by_date.items()):
        descriptions = list(dict.fromkeys(p["summary"].strip() for p in group if p["summary"].strip()))
        if descriptions and all(label.lower() in sky for label in descriptions):
            scores = [sky[p["summary"].strip().lower()] for p in group if p["summary"].strip()]
            summary = sky_labels[int(sum(scores) / len(scores) + 0.5)]
        else:
            # Keep the NWS wording (including "chance" or "slight chance") for mixed weather.
            weather = [p["summary"].strip() for p in group
                       if p["summary"].strip() and p["summary"].strip().lower() not in sky]
            summary = max(weather, key=weather.count) if weather else "Forecast available"

        chances = [p["precip"] for p in group if p["precip"] is not None]
        wet = [label for label in descriptions if WET_FORECAST.search(label)]
        headlines = wet.copy()
        if not wet and chances and max(chances) > 0:
            headlines.append(f"Precipitation chance up to {max(chances):g}%")
        temperatures, winds, wind_peaks, gusts = [], [], [], []
        for p in group:
            temp = p["temperature"]
            if isinstance(temp, (int, float)) and p["unit"] in ("F", "C"):
                temperatures.append(temp if p["unit"] == "F" else temp * 9 / 5 + 32)
            wind = (p["wind"] or "").strip().lower()
            if wind == "calm":
                winds.append(0)
            elif re.fullmatch(r"\d+(?:\.\d+)?(?:\s*(?:to|-)\s*\d+(?:\.\d+)?)?\s*mph", wind):
                speeds = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", wind)]
                winds.append(sum(speeds) / len(speeds))
                wind_peaks.append(max(speeds))
            gusts.extend(int(speed) for speed in WIND_GUST.findall(p.get("detail", "")))
        peak_wind = max(wind_peaks, default=0)
        peak_gust = max(gusts, default=0)
        if peak_wind >= STRONG_WIND_MPH:
            headlines.append(f"Winds up to {peak_wind:g} mph")
        if peak_gust >= STRONG_WIND_MPH:
            headlines.append(f"Gusts up to {peak_gust} mph")
        if max(peak_wind, peak_gust) < STRONG_WIND_MPH:
            for label in descriptions:
                if re.search(r"\b(?:windy|strong winds?|high winds?|gusty)\b", label, re.I) and label not in headlines:
                    headlines.append(label)
        if headlines:
            summary = " · ".join(headlines)
        details = (f"Average precipitation chance {average(chances, '%')} · "
                   f"Temperature {average(temperatures, '°F')} · Wind {average(winds, ' mph')}")
        notes = list(dict.fromkeys(note for p in group for note in weather_signals(p)))
        if len(group) == 1:
            notes.append("Only one forecast period available.")
        rows.append((f"{day} · {summary}", details, notes))
    return rows


def weather_signals(period):
    """Flag readable forecast signals without estimating parcel impacts."""
    signals = []
    if re.search(r"\b(?:snow|blizzard|flurries)\b", period["summary"], re.IGNORECASE):
        signals.append("Snow mentioned")
    winds = [int(value) for value in re.findall(r"\d+", period["wind"])] if "mph" in period["wind"] else []
    if winds and max(winds) >= STRONG_WIND_MPH:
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
