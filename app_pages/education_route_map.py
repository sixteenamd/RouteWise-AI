"""Interactive map of the shipment’s two Census ZIP-area points."""
import gzip
import json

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
    if start == end:
        st.caption("Both endpoints share a ZIP-area center.")
    layers = [
        pdk.Layer("GeoJsonLayer", data=map_boundaries(), filled=True, stroked=True,
                  get_fill_color=[230, 238, 235], get_line_color=[170, 191, 190], line_width_min_pixels=1),
        pdk.Layer("LineLayer", data=[{"start": start, "end": end}], get_source_position="start",
                  get_target_position="end", get_color=[34, 83, 116], get_width=2),
        pdk.Layer("ScatterplotLayer", data=[
            {"position": start, "label": f"Origin {origin}", "color": [15, 118, 110]},
            {"position": end, "label": f"Destination {destination}", "color": [166, 54, 45]},
        ] if start != end else [{"position": start, "label": f"Origin and destination {origin}",
                                  "color": [15, 118, 110]}],
                  get_position="position", get_fill_color="color", get_radius=7, radius_units="pixels",
                  radius_min_pixels=5, radius_max_pixels=7,
                  stroked=True, get_line_color=[255, 255, 255], line_width_min_pixels=2, pickable=True),
    ]
    view = pdk.data_utils.compute_view([start, end])
    view.zoom = min(10, view.zoom - 1)
    st.pydeck_chart(pdk.Deck(layers=layers, initial_view_state=view, map_provider=None, map_style=None,
                             tooltip={"text": "{label}"}), height=270)
    st.caption("Source · U.S. Census cartographic boundaries and ZIP-area centers.")


@st.cache_data(show_spinner=False)
def map_boundaries():
    with gzip.open(REFERENCES / "census_state_boundaries_2024.geojson.gz", "rt", encoding="utf-8") as source:
        return json.load(source)
