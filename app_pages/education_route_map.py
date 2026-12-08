"""Interactive map of the shipment’s two Census ZIP-area points."""
import gzip
import json
from urllib.parse import quote

import pydeck as pdk
import streamlit as st

from src.education.public_data import REFERENCES


def render_shipment_map(shipment, endpoints):
    st.subheader("Shipment map")
    origin, destination = shipment["origin_zip"], shipment["destination_zip"]
    start, end = (point for _, point in endpoints)
    missing = list(dict.fromkeys(postal for postal, point in ((origin, start), (destination, end)) if point is None))
    if missing:
        st.caption(f"Map unavailable. No Census ZIP-area coordinates for {', '.join(missing)}.")
        return

    start, end = list(reversed(start)), list(reversed(end))

    st.caption(f"Origin {origin} (teal) → Destination {destination} (red). "
               "The straight line is illustrative and connects Census ZIP-area centers. It does not show the carrier’s route.")
    markers = [map_pin(start, f"Origin · {origin}", "#0f766e"),
               map_pin(end, f"Destination · {destination}", "#c0392b")]
    if start == end:
        st.caption("Both endpoints share a ZIP-area center.")
        markers = [map_pin(start, f"Origin {origin} · Destination {destination}", "#0f766e")]
    layers = [
        pdk.Layer("GeoJsonLayer", data=map_boundaries(), filled=True, stroked=True,
                  get_fill_color=[230, 238, 235], get_line_color=[170, 191, 190], line_width_min_pixels=1),
        pdk.Layer("LineLayer", data=[{"start": start, "end": end}], get_source_position="start",
                  get_target_position="end", get_color=[34, 83, 116], get_width=2),
        pdk.Layer("IconLayer", data=markers, get_position="position", get_icon="icon",
                  get_size=3, size_units="pixels", pickable=True),
    ]
    view = pdk.data_utils.compute_view([start, end])
    view.zoom = min(10, view.zoom - 1)
    st.pydeck_chart(pdk.Deck(layers=layers, initial_view_state=view, map_provider=None, map_style=None,
                             tooltip={"text": "{label}"}), height=270)
    st.caption("Source · U.S. Census cartographic boundaries and ZIP-area centers.")


def map_pin(position, label, color):
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="72" height="104" viewBox="0 0 18 26">'
           '<path d="M9 25C7 21 1 14 1 9a8 8 0 1 1 16 0c0 5-6 12-8 16Z" '
           f'fill="{color}"/></svg>')
    icon = {"url": "data:image/svg+xml," + quote(svg, safe=""), "width": 72, "height": 104,
            "anchorX": 36, "anchorY": 100}
    return {"position": position, "label": label, "icon": icon}


@st.cache_data(show_spinner=False)
def map_boundaries():
    with gzip.open(REFERENCES / "census_state_boundaries_2024.geojson.gz", "rt", encoding="utf-8") as source:
        return json.load(source)
