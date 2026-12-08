"""National NWS weather and shipment geography on one map."""
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from datetime import datetime, timedelta, timezone
from math import hypot
from urllib.parse import quote

import pydeck as pdk
import streamlit as st

from src.education.advisories import shipping_forecast
from src.education.map_weather import RADAR_BOUNDS, RADAR_SOURCE, radar_snapshot
from src.education.national_weather import HAZARDS, alert_features, national_alerts
from src.education.prediction import option_key, service_name
from src.education.pricing import zip_distance
from src.education.public_data import REFERENCES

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


@st.cache_data(show_spinner=False)
def map_zones():
    with gzip.open(REFERENCES / "nws_zone_boundaries_20260416.json.gz", "rt", encoding="utf-8") as source:
        return json.load(source)


def read_layer(fetch):
    try:
        return fetch()
    except (OSError, ValueError):
        return None


@st.cache_data(ttl=180, max_entries=1, show_spinner=False)
def cached_weather_layers():
    with ThreadPoolExecutor(max_workers=2) as executor:
        alerts = executor.submit(read_layer, national_alerts)
        radar = executor.submit(read_layer, radar_snapshot)
        return alerts.result(), radar.result()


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


def background_layers(boundaries, context, coordinates):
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
                                            for a in coordinates))[:6] if coordinates else []
    labels = []
    for city in near + [city for city in cities if city["rank"] <= 1]:
        if all(hypot(city["position"][0] - taken["position"][0],
                     city["position"][1] - taken["position"][1]) >= 1.5 for taken in labels):
            labels.append(city)
    layers.append(pdk.Layer("TextLayer", id="cities", data=labels, get_position="position", get_text="name",
                            get_color=[62, 78, 86], get_size=11, size_min_pixels=10, size_max_pixels=12, get_text_anchor=pdk.types.String("start"),
                            get_pixel_offset=[4, -4], size_units="pixels", pickable=False))
    return layers


def radar_layer(png):
    # A bare string is serialized as an accessor (@@=data:...), which Deck.gl tries to parse.
    return pdk.Layer("BitmapLayer", id="observed-radar", bounds=RADAR_BOUNDS, image=pdk.types.String(png),
                     opacity=.57, _image_coordinate_system=1)


def hazard_legend():
    entries = " · ".join(f'<span style="white-space:nowrap;color:rgb{color}">● {label}</span>'
                         for label, _, color in HAZARDS)
    st.markdown(entries, unsafe_allow_html=True)


def show_alert(row):
    st.write(f"**{row['event']}** · {row['severity']}")
    st.caption(f"Active in NWS feed · {row['status']} · {row['message']}")
    st.text(row["area"])
    st.caption(f"Issued {row['issued']:%b %d, %Y %H:%M %Z} · Expires {row['expires']:%b %d, %Y %H:%M %Z}")
    if row["description"]:
        st.text(row["description"])
    st.markdown(f"[Official NWS alert]({row['source']})")


def render_alert_list(rows, unplaced, selected):
    if selected is not None:
        st.markdown("**Selected weather hazard**")
        show_alert(selected)
    if rows:
        with st.expander("Browse active NWS alerts"):
            st.caption("Select a row for details. Alerts without complete official geometry remain listed.")
            table = [{"Event": row["event"], "Severity": row["severity"], "Affected area": row["area"],
                      "Map coverage": "Unavailable or partial" if index in unplaced else "Official geometry"}
                     for index, row in enumerate(rows)]
            table_key = "rw_national_alert_table_" + f"{len(rows)}_{int(max(row['issued'].timestamp() for row in rows))}"
            event = st.dataframe(table, hide_index=True, selection_mode="single-row", on_select="rerun",
                                 key=table_key)
            if event.selection.rows and event.selection.rows[0] < len(rows):
                show_alert(rows[event.selection.rows[0]])


def endpoint_detail(pin, endpoints, forecasts, shipment, option):
    side = pin["side"]
    point = endpoints[side][1]
    forecast = (forecasts or {}).get(point) or {}
    st.markdown(f"**{pin['label']}**")
    if side == 0:
        periods = shipping_forecast(forecast, shipment["shipping_date"])
    elif option:
        first, last = option["window"]
        periods = [period for period in forecast.get("periods", ()) if first <= period["date"] <= last]
    else:
        periods = []
    if periods:
        st.write(f"NWS · {periods[0]['period']} · {periods[0]['summary']}")
        if forecast.get("source"):
            st.markdown(f"[Official NWS endpoint forecast]({forecast['source']})")
    else:
        st.caption("No NWS forecast is available for the planned departure or modeled arrival window.")


def render_shipment_map(shipment, endpoints, forecasts=None, option=None):
    st.subheader("National Weather & Shipment Map")
    postals = shipment["origin_zip"], shipment["destination_zip"]
    markers = []
    for index, ((state, point), postal, side, color) in enumerate(
        zip(endpoints, postals, ("Origin", "Destination"), (ORIGIN, DESTINATION))
    ):
        if point is not None:
            markers.append(map_pin(list(reversed(point)), f"{side} · {postal} · {state}", color) | {"side": index})

    with st.container(border=True, key="rw_shipment_intelligence"):
        distance = zip_distance(shipment)
        label = " → ".join(f"{postal} · {state}" for postal, (state, _) in zip(postals, endpoints))
        st.markdown(f"**{label}** · {distance:,.0f} mi between ZIP-area centers" if distance is not None else f"**{label}**")
        if option:
            start_date, end_date = option["window"]
            st.caption(f"{service_name(*option_key(option))} · Modeled arrival {start_date} to {end_date}")
        if len(markers) != 2:
            st.caption("A ZIP-area center is unavailable. Available geography and weather are shown.")

        with st.spinner("Loading national NWS weather…"):
            snapshot, radar = cached_weather_layers()
        now = datetime.now(timezone.utc)
        rows = [row for row in snapshot["alerts"] if row["expires"] > now] if snapshot else []
        zones = (read_layer(map_zones) or {}) if rows else {}
        features, unplaced = alert_features(rows, zones)
        if snapshot:
            timestamp = snapshot["retrieved"]
            st.caption(f"NWS alerts checked {timestamp:%b %d, %Y %H:%M UTC} · "
                       + (f"{len(rows)} active alerts returned." if rows else
                          "No active alerts reported." if not snapshot["incomplete"] else "No verified alerts returned."))
            if snapshot["incomplete"]:
                st.caption("The NWS feed was incomplete. Additional alerts may be active.")
        else:
            st.caption("National NWS alerts are currently unavailable.")
        if unplaced:
            st.caption(f"{len(unplaced)} alerts lack complete mapped geometry. See the alert list below.")
        if radar and now - radar[1] > timedelta(minutes=45):
            radar = None
        if radar:
            st.caption(f"Observed NOAA radar · {radar[1]:%b %d, %Y %H:%M UTC} · Reflectivity intensity. "
                       "It cannot identify precipitation type or predict future weather.")
        else:
            st.caption("Recent NOAA radar is unavailable. Alert and map layers load independently.")
        if features["features"]:
            hazard_legend()

        boundaries = read_layer(map_boundaries) or {"type": "FeatureCollection", "features": []}
        layers = background_layers(boundaries, read_layer(map_context) or {}, [pin["position"] for pin in markers])
        if radar:
            layers.append(radar_layer(radar[0]))
        if features["features"]:
            layers.append(pdk.Layer("GeoJsonLayer", id="national-hazards", data=features, pickable=True,
                                    get_fill_color="properties.fill", get_line_color="properties.line",
                                    line_width_min_pixels=1.25))
        if len(markers) == 2:
            start, end = (pin["position"] for pin in markers)
            if start == end:
                markers = [map_pin(start, f"Origin and destination · {postals[0]}", ORIGIN) | {"side": 0}]
            else:
                for name, width, first, last in (
                    ("route-outline", 7, [249, 253, 253], [249, 253, 253]),
                    ("shipment-link", 3.2, [12, 117, 105], [31, 92, 166]),
                ):
                    layers.append(pdk.Layer("ArcLayer", id=name, data=[{"start": start, "end": end}],
                                            get_source_position="start", get_target_position="end",
                                            get_source_color=first, get_target_color=last,
                                            get_width=width, great_circle=True))
        if markers:
            layers.append(pdk.Layer("IconLayer", id="zip-pins", data=markers, get_position="position",
                                    get_icon="icon", get_size=3, size_units="pixels", pickable=True))
        view = pdk.ViewState(longitude=-96, latitude=38.8, zoom=2.65, min_zoom=1.25, max_zoom=10)
        deck = pdk.Deck(layers=layers, initial_view_state=view, map_provider=None,
                        map_style=None, tooltip={"text": "{tooltip}"})
        # Streamlit substitutes a remote Carto style when a style is omitted. All geography is in our layers.
        deck.map_style = [""]
        event = st.pydeck_chart(deck,
                                height=460, key="rw_national_weather_map", on_select="rerun",
                                alt="Continental U.S. map with active NWS hazards, observed radar and shipment endpoints.")
        picks = event.selection.objects
        if picks.get("zip-pins"):
            endpoint_detail(picks["zip-pins"][0], endpoints, forecasts, shipment, option)
        hazards = picks.get("national-hazards", ())
        identifier = hazards[0].get("properties", {}).get("alert_id") if hazards else None
        selected = next((row for row in rows if row["id"] == identifier), None)
        render_alert_list(rows, set(unplaced), selected)
        st.caption("Drag to pan. Scroll or pinch to zoom.")
        st.caption("Teal pin · origin | Red pin · destination. The line illustrates geography. "
                   "A hazard crossing it does not establish a carrier impact.")
        st.markdown("Sources · [U.S. Census](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html)"
                    " · [Natural Earth](https://www.naturalearthdata.com/) · "
                    "[NWS active alerts](https://www.weather.gov/alerts) · "
                    f"[NOAA radar and legend]({RADAR_SOURCE})")
