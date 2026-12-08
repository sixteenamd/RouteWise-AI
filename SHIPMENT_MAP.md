# National Weather & Shipment Map

The Delivery Dashboard places the origin observation and departure forecast alongside the selected service’s destination arrival forecast. The national map follows those cards and precedes the modeled weather chart. It loads automatically. Drag to pan, scroll or pinch to zoom, or select a hazard or shipment marker to inspect it.

The map retains Jensley03’s ZIP-area markers, origin observation and selected-service arrival forecast. Census 2024 boundaries and Natural Earth cities, major roads, lakes, rivers and physical regions supply the offline geography. The arc connects Census ZIP-area centers. It is illustrative and does not map a carrier’s route or establish weather impacts. [Census boundaries](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html) · [Natural Earth terms](https://www.naturalearthdata.com/about/terms-of-use/)

## Current conditions and geographic coverage

- The national NWS feed starts at the unfiltered active alert endpoint and follows supported pagination links on the same official host. The reader detects loops, malformed responses, partial page failures and a 12-page safety limit. Alert IDs deduplicate repeat records. Explicit CAP update and cancellation references supersede earlier messages, while independent hazards may overlap. Issue and expiration times are checked against UTC. The map uses NWS severity and event classification and shows the feed retrieval timestamp. [NWS national map](https://www.weather.gov/) · [NWS active alerts](https://api.weather.gov/alerts/active) · [NWS alerts documentation](https://www.weather.gov/documentation/services-web-alerts)
- NWS-provided alert polygons take precedence. For polygon-less alerts, the published 2026-04-16 NWS cartographic county and public forecast-zone release is matched by official zone ID. Boundaries are simplified for display. Marine, fire, unrecognized or subsequently revised zones may be unavailable or partial. The national list retains those alerts and their official source. [NWS county boundaries](https://www.weather.gov/gis/Counties) · [NWS public forecast zones](https://www.weather.gov/gis/PublicZones)
- NOAA/NCEP CONUS quality-controlled base reflectivity is retrieved at the WMS-advertised observation time and skipped past 45 minutes. Reflectivity intensity cannot identify precipitation type and provides no future forecast. The radar and national alert requests run independently and share a three-minute cache. A radar outage leaves the warning and basemap layers available. A feed outage has its own status, separate from a successful response with zero alerts. Endpoint forecasts and origin observations keep their existing weather-service windows. [NOAA open geo server](https://opengeo.ncep.noaa.gov/geoserver/web/) · [NWS radar and legend](https://radar.weather.gov/)

## DeckGL reproduction and fix

The original BitmapLayer handed a raw PNG data URI to PyDeck 0.9.3. Its serialized JSON contained `"image":"@@=data:image/png;base64,..." `. DeckGL interpreted the expression marker and failed on the colon after `data`. Chromium reproduced the visible error and console stack in Streamlit 1.68.0. Wrapping the value in `pdk.types.String` serializes `"image":"data:image/png;base64,..." `. The radar decoder then receives the literal image URL. The existing IconLayer URLs were already nested data values. Genuine data accessors, including `get_position` and `properties.fill`, still use expression conversion.

The dashboard specifies an empty local map style to avoid Streamlit’s automatic remote Carto style. All required geography is in the deck layers, and all zooming and panning work there. The browser checks used Chromium with Streamlit 1.68.0 and PyDeck 0.9.3. The private hosted app returned an access screen, so its exact running dependency versions and production console were unavailable.

## Rebuild official zone boundaries

Use an isolated builder with Shapely 2.2.0 and PyShp 3.1.13. Extract the dated NWS archives and preserve each shapefile’s accompanying DBF and SHX.

| Archive | SHA-256 |
| --- | --- |
| [Counties, c_16ap26.zip](https://www.weather.gov/source/gis/Shapefiles/County/c_16ap26.zip) | `503f9d697a97bdbfd8a7cfe6b3b666801f43392fa220294987a68cac0bd3f03b` |
| [Public zones, z_16ap26.zip](https://www.weather.gov/source/gis/Shapefiles/WSOM/z_16ap26.zip) | `010dc5eab64b6e326c969e252bd016f56a037b0444df8303658707bca4cc7fd8` |

```bash
python scripts/build_nws_zone_boundaries.py c_16ap26.shp z_16ap26.shp references/nws_zone_boundaries_20260416.json.gz
```

The resulting file has 7,349 NWS county and forecast-zone IDs. Refresh it when NWS updates the shapefiles. No GIS builder dependencies are required by Streamlit.

## Rebuild the basemap

Install `pyshp==2.3.1` in an isolated builder environment. Place the Natural Earth downloads below in a directory under the listed local filenames. The builder verifies the byte digests.

| File | Source |
| --- | --- |
| `cities.zip` | [50m populated places](https://naturalearth.s3.amazonaws.com/50m_cultural/ne_50m_populated_places.zip) |
| `roads.zip` | [10m roads](https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_roads.zip) |
| `lakes.zip` | [50m lakes](https://naturalearth.s3.amazonaws.com/50m_physical/ne_50m_lakes.zip) |
| `rivers.zip` | [50m rivers](https://naturalearth.s3.amazonaws.com/50m_physical/ne_50m_rivers_lake_centerlines.zip) |
| `relief.zip` | [50m physical regions](https://naturalearth.s3.amazonaws.com/50m_physical/ne_50m_geography_regions_polys.zip) |

```bash
python scripts/build_intelligence_basemap.py /path/to/natural-earth-downloads
```
