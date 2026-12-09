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
from src.education.carrier_routes import (
    DISCLOSURE, SERVICES, estimate_route, facility_catalog, miles_between, road_catalog, valid_point,
)
from src.education.map_weather import RADAR_BOUNDS, RADAR_SOURCE, radar_snapshot
from src.education.national_weather import HAZARDS, alert_features, national_alerts
from src.education.prediction import option_key, service_name
from src.education.pricing import zip_distance
from src.education.public_data import REFERENCES

ORIGIN = "#0f766e"
DESTINATION = "#c0392b"
ROUTE_COLORS = {"USPS": [24, 80, 156], "UPS": [130, 78, 26], "FEDEX": [105, 44, 150]}
AIR = [172, 48, 118]
SCHEMATIC = [74, 86, 101]
ROAD_SOURCE = "https://routing.openstreetmap.de/about.html"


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


def route_controls(option):
    columns = st.columns([2, 1, 1], vertical_alignment="bottom")
    follow = "Match dashboard selection"
    service = columns[0].selectbox(
        "Map route service", (follow, *SERVICES),
        format_func=lambda value: value if value == follow else service_name(*value),
        key="rw_map_service", help="This selection changes only the route drawn on the map.",
    )
    show_facilities = columns[1].toggle("Show facilities", value=True, key="rw_map_facilities")
    show_direct = columns[2].toggle("Compare direct line", key="rw_map_direct")
    if service == follow:
        service = option_key(option) if option else ("USPS", "GROUND_ADVANTAGE")
    surface_only = SERVICES.get(service, False) and st.toggle(
        "Show surface-only scenario", key="rw_map_surface",
        help="Map only. An expedited service can travel by surface; any air leg shown here is hypothetical.",
    )
    return service, show_facilities, show_direct, surface_only


def dashed_segments(points, kind):
    segments = []
    for start, end in zip(points, points[1:]):
        count = min(28, max(4, int(miles_between(start, end) / 40)))
        for index in range(count):
            length = .58 if kind == "air" else .32
            path = [[a + (b - a) * ratio / count for a, b in zip(start, end)]
                    for ratio in (index, index + length)]
            segments.append({"path": path})
    return segments


def route_layers(route, service, markers, show_facilities, show_direct):
    layers = []
    color = ROUTE_COLORS.get(service[0], SCHEMATIC)
    if show_direct and len(markers) == 2:
        start, end = (pin["position"] for pin in markers)
        layers.append(pdk.Layer("ArcLayer", id="direct-comparison", data=[{"start": start, "end": end}],
                                get_source_position="start", get_target_position="end",
                                get_source_color=[78, 98, 111, 145], get_target_color=[78, 98, 111, 145],
                                get_width=1.5, great_circle=True))
    for kind, line_color, width in (("road", color, 3.5), ("schematic", SCHEMATIC, 3), ("air", AIR, 4)):
        data = [segment for leg in route.legs if leg.kind == kind
                for segment in ([{"path": leg.points}] if kind == "road" else dashed_segments(leg.points, kind))]
        if data:
            if kind == "road":
                layers.append(pdk.Layer("PathLayer", id="route-outline", data=data, get_path="path",
                                        get_color=[249, 253, 253], width_min_pixels=7))
            layers.append(pdk.Layer("PathLayer", id=f"shipment-{kind}", data=data, get_path="path",
                                    get_color=line_color, width_min_pixels=width, cap_rounded=True))
    if show_facilities and route.facilities:
        points = [{"id": facility.id, "position": facility.position,
                   "tooltip": f"{index}. {facility.name} · {facility.role}"}
                  for index, facility in enumerate(route.facilities, start=1)]
        layers.append(pdk.Layer("ScatterplotLayer", id="carrier-facilities", data=points,
                                get_position="position", get_radius=7, radius_units="pixels",
                                radius_min_pixels=5, radius_max_pixels=8, stroked=True, get_fill_color=color, get_line_color=[255, 255, 255],
                                line_width_min_pixels=2, pickable=True))
    return layers


def route_summary(route, service, coverage, show_facilities, show_direct):
    kinds = {leg.kind for leg in route.legs}
    mileage = sum(leg.miles for leg in route.legs if leg.miles is not None)
    st.caption(f"{service_name(*service)} · {len(route.facilities)} modeled facilities · {route.note}")
    if route.legs:
        sources = []
        if "road" in kinds:
            mileage_label = "Road-served legs only" if kinds != {"road"} else "Estimated road mileage"
            sources.append(f"{mileage_label} {mileage:,.0f} mi on cached OSRM car geometry")
        if "schematic" in kinds:
            sources.append("Schematic connectors where road geometry is unavailable")
        if "air" in kinds:
            sources.append("Hypothetical air connection")
        st.caption(" · ".join(sources))
    legend = ["Teal pin · origin", "Red pin · destination"]
    if show_facilities and route.facilities:
        legend.append("Carrier-colored dots · documented facilities")
    if "road" in kinds:
        legend.append("Solid carrier-colored line · cached car roads")
    if "schematic" in kinds:
        legend.append("Gray dashed line · schematic")
    if "air" in kinds:
        legend.append("Magenta dashed line · hypothetical air")
    if show_direct and route.legs:
        legend.append("Thin gray arc · direct ZIP comparison")
    st.caption("  |  ".join(legend))

    with st.expander("Route facilities, sources & methodology"):
        if route.facilities:
            for index, facility in enumerate(route.facilities, start=1):
                place = ", ".join(part for part in (facility.address, facility.city, facility.state) if part)
                st.write(f"**{index}. {facility.name}** · {facility.role.title()} · {place}")
                st.markdown(f"[Public facility record]({facility.source})")
        else:
            st.caption("No facility stops are modeled for this view.")
        if coverage:
            st.caption("Facility snapshot v1 · " + " · ".join(
                f"{carrier} {data['count']} facilities across {len(data['jurisdictions'])} states/DC"
                for carrier, data in sorted(coverage.items())
            ))
        st.caption("Facilities come from EPA ECHO and USPS PostalPro, with U.S. Census address geocodes where available. "
                   "Geocodes are approximate. Facility roles are public record descriptions; current operations, "
                   "shipment handling and connections are unconfirmed. Coverage varies by carrier and region.")
        st.caption("The map uses nearby same-carrier facilities only on sufficiently long routes with a reasonable "
                   "detour. It may add one in-corridor sorting facility. Expedited services have a hypothetical "
                   "air scenario only where both endpoints have documented nearby gateways. Cached road mileage "
                   "uses an automobile profile and can omit commercial vehicle restrictions.")


def render_shipment_map(shipment, endpoints, forecasts=None, option=None):
    st.subheader("National Weather & Shipment Map")
    postals = shipment["origin_zip"], shipment["destination_zip"]
    positions = [tuple(reversed(point)) if point is not None else None for _, point in endpoints]
    start, end = (point if valid_point(point) else None for point in positions)
    markers = []
    for index, (point, (state, _), postal, side, color) in enumerate(
        zip((start, end), endpoints, postals, ("Origin", "Destination"), (ORIGIN, DESTINATION))
    ):
        if point is not None:
            markers.append(map_pin(point, f"{side} · {postal} · {state}", color) | {"side": index})

    with st.container(border=True, key="rw_shipment_intelligence"):
        distance = zip_distance(shipment)
        label = " → ".join(f"{postal} · {state}" for postal, (state, _) in zip(postals, endpoints))
        st.markdown(f"**{label}** · {distance:,.0f} mi between ZIP-area centers" if distance is not None else f"**{label}**")
        if option:
            start_date, end_date = option["window"]
            st.caption(f"Dashboard selection · {service_name(*option_key(option))} · Modeled arrival {start_date} to {end_date}")
        st.markdown("**Estimated Carrier Network Route**")
        service, show_facilities, show_direct, surface_only = route_controls(option)
        coverage, facilities = read_layer(facility_catalog) or ({}, ())
        roads = read_layer(road_catalog) or {}
        route = estimate_route(start, end, service, facilities, roads,
                               same_zip=postals[0] == postals[1], surface_only=surface_only)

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
        if len(markers) == 2 and (start == end or postals[0] == postals[1]):
            markers = [map_pin(start, f"Origin and destination · {postals[0]}", ORIGIN) | {"side": 0}]
        layers.extend(route_layers(route, service, markers, show_facilities, show_direct))
        if markers:
            layers.append(pdk.Layer("IconLayer", id="zip-pins", data=markers, get_position="position",
                                    get_icon="icon", get_size=3, size_units="pixels", pickable=True))
        agent = st.context.headers.get("User-Agent", "")
        mobile = "Mobile" in agent or "Android" in agent
        view = pdk.ViewState(longitude=-96, latitude=38.8, zoom=1.9 if mobile else 2.65, min_zoom=1.25, max_zoom=10)
        deck = pdk.Deck(layers=layers, initial_view_state=view, map_provider=None,
                        map_style=None, tooltip={"text": "{tooltip}"})
        # Streamlit substitutes a remote Carto style when a style is omitted. All geography is in our layers.
        deck.map_style = [""]
        event = st.pydeck_chart(deck,
                                height=460, key="rw_national_weather_map", on_select="rerun",
                                alt="Continental U.S. map with the illustrative shipment route, carrier facilities, radar and NWS hazards.")
        picks = event.selection.objects
        if picks.get("zip-pins"):
            endpoint_detail(picks["zip-pins"][0], endpoints, forecasts, shipment, option)
        facility_picks = picks.get("carrier-facilities", ()) if show_facilities else ()
        if facility_picks:
            selected_id = facility_picks[0].get("id")
            selected_facility = next((item for item in route.facilities if item.id == selected_id), None)
            if selected_facility:
                st.write(f"**{selected_facility.name}** · {selected_facility.role.title()}")
                st.markdown(f"[Public facility record]({selected_facility.source})")
        hazards = picks.get("national-hazards", ())
        identifier = hazards[0].get("properties", {}).get("alert_id") if hazards else None
        selected = next((row for row in rows if row["id"] == identifier), None)
        render_alert_list(rows, set(unplaced), selected)
        st.caption("Drag to pan. Scroll or pinch to zoom.")
        route_summary(route, service, coverage, show_facilities, show_direct)
        st.caption(DISCLOSURE)
        st.caption("A weather hazard crossing the map line does not establish a carrier impact.")
        if any(leg.kind == "road" for leg in route.legs):
            st.markdown(f"[OSRM automobile routing]({ROAD_SOURCE}) · "
                        "Data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) "
                        "([ODbL](https://opendatacommons.org/licenses/odbl/)) · "
                        "[Fix the map](https://www.openstreetmap.org/fixthemap)")
        st.markdown("Sources · [U.S. Census](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html)"
                    " · [Natural Earth](https://www.naturalearthdata.com/) · "
                    "[NWS active alerts](https://www.weather.gov/alerts) · "
                    f"[NOAA radar and legend]({RADAR_SOURCE})")
