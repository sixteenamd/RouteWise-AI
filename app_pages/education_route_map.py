"""Offline geographic shipment map with optional, scoped public weather layers."""
import gzip
import json
from datetime import datetime, timedelta, timezone
from math import hypot
from urllib.parse import quote

import pydeck as pdk
import streamlit as st

from src.education.advisories import shipping_forecast, timestamp
from src.education.map_weather import RADAR_BOUNDS, RADAR_SOURCE, point_alerts, radar_snapshot
from src.education.prediction import option_key, service_name
from src.education.pricing import zip_distance
from src.education.public_data import REFERENCES

LAYERS = ("Overview", "Temperature", "Precipitation", "Wind", "Active alerts", "Radar")
TIMELINE = ("Departure", "Estimated transit", "Arrival")
ORIGIN = "#0f766e"
DESTINATION = "#c0392b"


@st.cache_data(show_spinner=False)
def map_boundaries():
    with gzip.open(REFERENCES / "census_state_boundaries_2024.geojson.gz", "rt", encoding="utf-8") as source:
        return json.load(source)


@st.cache_data(show_spinner=False)
def map_context():
    with gzip.open(REFERENCES / "shipment_basemap_v1.json.gz", "rt", encoding="utf-8") as source:
        return json.load(source)


@st.cache_data(ttl=240, max_entries=96, show_spinner=False)
def cached_point_alerts(point):
    return point_alerts(point)


@st.cache_data(ttl=240, max_entries=1, show_spinner=False)
def cached_radar():
    return radar_snapshot()


def reset_map():
    st.session_state["rw_map_focus"] = "Fit shipment"
    st.session_state["rw_map_revision"] = st.session_state.get("rw_map_revision", 0) + 1


def map_pin(position, label, color):
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="72" height="104" viewBox="0 0 18 26">'
           '<path d="M9 25C7 21 1 14 1 9a8 8 0 1 1 16 0c0 5-6 12-8 16Z" '
           f'fill="{color}"/></svg>')
    icon = {"url": "data:image/svg+xml," + quote(svg, safe=""), "width": 72, "height": 104,
            "anchorX": 36, "anchorY": 100}
    return {"position": position, "label": label, "tooltip": label, "icon": icon}


@st.cache_data(show_spinner=False)
def state_label_points(boundaries):
    labels = []
    for feature in boundaries["features"]:
        geometry = feature["geometry"]
        polygons = geometry["coordinates"]
        rings = [polygon[0] for polygon in polygons] if geometry["type"] == "MultiPolygon" else polygons[:1]
        xys = max(rings, key=len)
        lng, lat = zip(*xys)
        width, height = max(lng) - min(lng), max(lat) - min(lat)
        if 1.5 < width < 21 and 1.5 < height < 14:
            labels.append({"name": feature["properties"]["state"],
                           "position": [min(lng) + width / 2, min(lat) + height / 2]})
    return labels


def background_layers(boundaries, context, coordinates, focus):
    layers = [pdk.Layer("GeoJsonLayer", id="states", data=boundaries, pickable=False,
                        get_fill_color=[239, 241, 232], get_line_color=[173, 189, 187],
                        stroked=True, line_width_min_pixels=0.75)]
    for name, line, fill, weight in (
        ("relief", [195, 201, 172], [225, 230, 205, 120], 0.35),
        ("lakes", [165, 204, 218], [204, 226, 234, 255], 0.7),
        ("rivers", [172, 203, 217, 180], None, 0.65),
        ("roads", [171, 159, 135, 150], None, 0.85),
    ):
        if context.get(name):
            layers.append(pdk.Layer("GeoJsonLayer", id=name, data=context[name], pickable=False,
                                    get_line_color=line, get_fill_color=fill,
                                    filled=fill is not None, stroked=True, line_width_min_pixels=weight))
    layers.append(pdk.Layer("TextLayer", id="state-labels", data=state_label_points(boundaries),
                            get_position="position", get_text="name", get_size=9, size_min_pixels=8, size_max_pixels=10,
                            get_color=[116, 131, 113, 220], size_units="pixels", pickable=False))
    cities = context.get("cities", ())
    near = sorted(cities, key=lambda c: min(hypot(c["position"][0] - a[0], c["position"][1] - a[1])
                                            for a in coordinates))[:6]
    labels = []
    for city in near + [city for city in cities if city["rank"] <= (3 if focus != "Fit shipment" else 1)]:
        if all(hypot(city["position"][0] - taken["position"][0],
                     city["position"][1] - taken["position"][1]) >= 1.5 for taken in labels):
            labels.append(city)
    layers.append(pdk.Layer("TextLayer", id="cities", data=labels, get_position="position", get_text="name",
                            get_color=[62, 78, 86], get_size=11, size_min_pixels=10, size_max_pixels=12, get_text_anchor=pdk.types.String("start"),
                            get_pixel_offset=[4, -4], size_units="pixels", pickable=False))
    return layers


def weather_values(overlay, start, end, periods, selected):
    position = start if selected == "Departure" else end
    values = {"Temperature": ("temperature", ""), "Precipitation": ("precip", "%"), "Wind": ("wind", "")}
    key, suffix = values[overlay]
    datum = periods[0] if periods else {}
    number = datum.get(key)
    if number is None or number == "":
        return [], "No NWS forecast for this selection."
    unit = f"°{datum.get('unit') or ''}" if key == "temperature" else suffix
    report = f"{number}{unit}"
    tag = f"NWS {datum['period']} forecast · {report}"
    layer = pdk.Layer("ScatterplotLayer", id="weather", data=[{"position": position, "tooltip": tag}],
                      get_position="position", get_radius=4, radius_units="pixels", radius_min_pixels=3,
                      radius_max_pixels=6, get_fill_color=[71, 138, 226, 85], get_line_color=[47, 107, 167],
                      stroked=True, line_width_min_pixels=1.5, pickable=True)
    return [layer], tag


def active_map_alerts(endpoints):
    combined = {}
    failed = 0
    now = datetime.now(timezone.utc)
    for side, (_, point) in zip(("Origin", "Destination"), endpoints):
        try:
            for row in cached_point_alerts(point):
                if timestamp(row["expires"]) <= now:
                    continue
                key = row["id"] or (row["event"], row["area"], row["issued"])
                alert = combined.setdefault(key, row | {"endpoints": []})
                alert["endpoints"].append(side)
        except (OSError, ValueError, KeyError, TypeError):
            failed += 1
    return list(combined.values()), failed


def alert_details(alerts, chosen=None):
    labels = [f"{row['event']} · {', '.join(row['endpoints'])}" for row in alerts]
    selected = st.selectbox("Inspect an endpoint alert", range(len(alerts)),
                            index=chosen or 0, format_func=labels.__getitem__)
    row = alerts[selected]
    st.write(f"**{row['event']}** · {row['severity']}")
    st.caption(f"Affected area · {row['area']}")
    st.caption(f"Issued {row['issued']} · Expires {row['expires']}")
    if row["description"]:
        st.text(row["description"])
    st.markdown(f"[Official NWS alert]({row['source']})")
    if not row["geometry"]:
        st.caption("NWS did not publish a polygon for this alert. The text still applies to a checked endpoint.")


def render_shipment_map(shipment, endpoints, forecasts=None, option=None):
    st.subheader("Shipment Intelligence Map")
    zip_codes = shipment["origin_zip"], shipment["destination_zip"]
    missing = list(dict.fromkeys(postal for postal, (_, point) in zip(zip_codes, endpoints) if point is None))
    if missing:
        st.caption(f"Map unavailable. No Census ZIP-area coordinates for {', '.join(missing)}.")
        return
    points = tuple(point for _, point in endpoints)
    start, end = (list(reversed(point)) for point in points)
    (origin, destination) = (f"{postal} · {state}" for postal, (state, _) in zip(zip_codes, endpoints))
    distance = zip_distance(shipment)
    arrival = option["window"] if option else None
    service = service_name(*option_key(option)) if option else "Modeled service unavailable"

    with st.container(border=True, key="rw_shipment_intelligence"):
        st.markdown(f"**{origin} → {destination}** · {distance:,.0f} mi between ZIP-area centers"
                    if distance is not None else f"**{origin} → {destination}**")
        st.caption(f"{service} · Modeled arrival {arrival[0]} to {arrival[1]}" if arrival else service)
        settings, focus_controls, reset = st.columns([2, 1.4, 1])
        layer = settings.selectbox("Map layer", LAYERS, key="rw_map_layer")
        focus = focus_controls.selectbox("Map view", ("Fit shipment", "Origin", "Destination"),
                                         key="rw_map_focus")
        reset.button("Reset map view", on_click=reset_map)
        stage = st.radio("Weather timeline", TIMELINE, horizontal=True, key="rw_route_timeline")
        forecasts = forecasts or {}
        launch, arrival_forecast = (forecasts.get(point) or {} for point in points)
        periods = []
        if stage == "Departure":
            day = shipment["shipping_date"]
            periods = shipping_forecast(launch, day)
            st.caption(f"Departure · {day:%b %d} · origin ZIP-area forecast")
        elif stage == "Arrival" and arrival:
            dates = sorted({p["date"] for p in arrival_forecast.get("periods", ())
                            if arrival[0] <= p["date"] <= arrival[1]})
            if dates:
                pick = st.selectbox("Arrival forecast date", dates, key=f"rw_map_dates_{'_'.join(dates)}")
                periods = [p for p in arrival_forecast["periods"] if p["date"] == pick]
            else:
                st.caption("No NWS forecast dates are available within this arrival window.")
        else:
            st.caption("Carrier routing and intermediate facilities are unknown. Choose Departure or Arrival to inspect an endpoint forecast."
                       if stage == "Estimated transit" else "A modeled arrival window is unavailable.")

        try:
            boundaries = map_boundaries()
        except (OSError, ValueError):
            boundaries = {"type": "FeatureCollection", "features": []}
            st.caption("Census boundaries are unavailable. Endpoint locations are still shown.")
        try:
            context = map_context()
        except (OSError, ValueError):
            context = {}
            st.caption("Detailed geography is unavailable. The map still shows the shipment endpoints.")
        layers = background_layers(boundaries, context, (start, end), focus)
        polylines = [{"start": start, "end": end}]
        markers = [map_pin(start, f"Origin · {origin}", ORIGIN), map_pin(end, f"Destination · {destination}", DESTINATION)]
        if start == end:
            markers = [map_pin(start, f"Origin and destination · {origin}", ORIGIN)]
        alert_rows = []
        forecast_layer = False
        if layer == "Radar":
            try:
                png, when = cached_radar()
                if datetime.now(timezone.utc) - when > timedelta(minutes=45):
                    raise ValueError("NOAA radar frame has expired.")
                st.caption(f"Observed NOAA radar · {when:%b %d, %H:%M UTC}. Colors show reflectivity intensity. "
                           "Radar does not show future conditions.")
                layers.append(pdk.Layer("BitmapLayer", id="radar", bounds=RADAR_BOUNDS, image=png, opacity=.65))
            except (OSError, ValueError):
                st.caption("Recent NOAA radar is unavailable. The local basemap is still available.")
            st.markdown(f"[NOAA radar and legend]({RADAR_SOURCE})")
        elif layer == "Active alerts":
            alert_rows, failed = active_map_alerts(endpoints)
            features = [{"type": "Feature", "geometry": row["geometry"],
                         "properties": {"tooltip": row["event"], "alert_index": index}}
                        for index, row in enumerate(alert_rows) if row["geometry"]]
            if features:
                layers.append(pdk.Layer("GeoJsonLayer", id="endpoint-alerts", pickable=True,
                                        data={"type": "FeatureCollection", "features": features},
                                        get_fill_color=[225, 130, 30, 78], get_line_color=[158, 78, 16],
                                        line_width_min_pixels=1.5))
            if alert_rows:
                st.caption(f"{len(alert_rows)} active endpoint alerts · Amber indicates official warning/advisory polygons.")
            elif failed < len(endpoints):
                st.caption("No active alerts were found for the checked ZIP-area centers.")
            if failed:
                st.caption(f"NWS alert data unavailable for {failed} endpoint{'s' if failed > 1 else ''}.")
        elif layer in ("Temperature", "Precipitation", "Wind"):
            weather, label = weather_values(layer, start, end, periods, stage)
            layers.extend(weather)
            forecast_layer = bool(weather)
            st.caption(label + (" · Blue ring marks the forecast endpoint." if weather else ""))
        elif periods:
            st.caption(f"NWS forecast · {periods[0]['period']} · {periods[0]['summary']}")

        if start != end:
            layers.extend([
                pdk.Layer("ArcLayer", id="route-outline", data=polylines, get_source_position="start",
                          get_target_position="end", get_source_color=[249, 253, 253, 255],
                          get_target_color=[249, 253, 253, 255], get_width=7, great_circle=True),
                pdk.Layer("ArcLayer", id="shipment-link", data=polylines, get_source_position="start",
                          get_target_position="end", get_source_color=[12, 117, 105, 255],
                          get_target_color=[31, 92, 166, 255], get_width=3.2, great_circle=True),
            ])
        layers.append(pdk.Layer("IconLayer", id="zip-pins", data=markers, get_position="position",
                                get_icon="icon", get_size=3, size_units="pixels", pickable=True))
        coordinates = [start, end] if focus == "Fit shipment" else [start] if focus == "Origin" else [end]
        view = pdk.data_utils.compute_view(coordinates)
        view.zoom = min(10, view.zoom - 0.65) if len(coordinates) == 2 and start != end else 6.7
        revision = st.session_state.get("rw_map_revision", 0)
        event = st.pydeck_chart(pdk.Deck(layers=layers, initial_view_state=view, map_provider=None, map_style=None,
                                         tooltip={"text": "{tooltip}"}),
                                height=410, key=f"rw_route_map_{focus}_{layer}_{revision}",
                                on_select="rerun" if layer == "Active alerts" or forecast_layer else "ignore",
                                alt=f"Shipment map from {origin} to {destination}. An illustrative line connects the ZIP-area points.")
        if alert_rows:
            picks = event.selection.objects.get("endpoint-alerts", [])
            index = picks[0].get("properties", {}).get("alert_index") if picks else None
            alert_details(alert_rows, index if index in range(len(alert_rows)) else None)
        if forecast_layer:
            feed = launch if stage == "Departure" else arrival_forecast
            endpoint = origin if stage == "Departure" else destination
            marker = ("Origin" if stage == "Departure" else "Destination") + f" · {endpoint}"
            picks = event.selection.objects
            if picks.get("weather") or any(pin.get("label") == marker for pin in picks.get("zip-pins", ())):
                show_map_forecast(periods[0], feed, endpoint)
            else:
                with st.expander("Inspect endpoint forecast"):
                    show_map_forecast(periods[0], feed, endpoint)
        st.caption("Teal pin · origin | Red pin · destination. The curved line illustrates geography. Carrier routing is unknown.")
        st.markdown("Geography · [U.S. Census](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html)"
                    " · [Natural Earth](https://www.naturalearthdata.com/) · "
                    "Forecasts and warnings · [NWS](https://www.weather.gov/documentation/services-web-api)")


def show_map_forecast(period, feed, endpoint):
    st.write(f"**NWS forecast · {endpoint}** · {period['period']} · {period['summary']}")
    st.caption(f"Forecast date {period['date']} · period ends {period['until']}")
    if period.get("detail"):
        st.text(period["detail"])
    source = feed.get("source")
    if source:
        st.markdown(f"[Official NWS endpoint forecast]({source})")
    if feed.get("retrieved"):
        st.caption(f"NWS forecast retrieved {feed['retrieved']}")
