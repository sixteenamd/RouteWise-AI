# Shipment Intelligence Map

The map builds on Jensley03’s ZIP-area endpoints, compact markers, origin observation, and service-specific arrival forecast. Users now have a detailed offline basemap, pan and zoom, endpoint focus, reset, an illustrative arc, and a departure/transit/arrival forecast selector.

| Reference | Pattern adapted for RouteWise |
| --- | --- |
| [CARTO Voyager](https://carto.com/location-data-services/basemaps/) | A quiet hierarchy of land, water, roads and city labels keeps an overlay legible. The vendor advertises a keyed free tier with usage limits. The app uses local public-domain geography and requires no account or billing relationship. |
| [Windy](https://www.windy.com/) | Weather variables and map controls are kept together so users can change the question without losing geographic context. Windy’s overlay showed a WebGL startup error in this browser. RouteWise uses a separate endpoint summary and preserves its basemap when a weather layer fails. |
| [AfterShip](https://www.aftership.com/tracking/tracking-page) | Delivery expectations are presented in a small journey sequence. RouteWise uses departure, modeled transit, and arrival as scenario stages. Saved tracking events remain in My Shipments. |
| [NWS Radar](https://radar.weather.gov/) | Radar has its own timestamp and interpretation legend. A current observed frame is visually distinct from forecast period values. |
| [Make with MapLibre](https://makewithmaplibre.com/demos/) | Layered geography, toggling overlays, and interactive marks provide detail on demand. RouteWise keeps its existing deck.gl integration and uses accessible native controls and text alongside the canvas. |

## Data and behavior

The background uses Census 2024 1:20m cartographic boundaries and Natural Earth cities, major highways, lakes, rivers and physical regions. Topography uses labeled geographic region geometry and subdued terrain tints. It has no street-level routing. Road segments show geographic context. The shipment arc connects Census ZIP-area reference points. [Census boundaries](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html) · [Natural Earth terms](https://www.naturalearthdata.com/about/terms-of-use/)

The temperature, precipitation, and wind layers use dated NWS endpoint forecasts. Pick a day in the selected service’s modeled arrival window to inspect forecast periods for that destination. The current origin station reading remains separately labeled. There are no intermediate predictions or carrier locations. [NWS API documentation](https://www.weather.gov/documentation/services-web-api)

Active warnings use the official ZIP-center point filter and retain only alerts active at retrieval and display. The view draws only polygons supplied by NWS and lists geometry-less alerts separately. The alert inspector shows affected area, severity, issuance, expiration, and an official link. Statewide advisories remain in the expandable advisory section. [NWS alerts documentation](https://www.weather.gov/documentation/services-web-alerts)

Radar requests the timestamp advertised by the NOAA/NCEP CONUS reflectivity WMS and uses that exact frame. It is a public radar image and says nothing about later conditions. The interface skips frames more than 45 minutes old. Point alerts and radar are fetched only when selected and cached for four minutes. The existing NWS forecasts and station observations remain, including missing and outside-window states. [NOAA open geo server](https://opengeo.ncep.noaa.gov/geoserver/web/) · [NWS radar and legend](https://radar.weather.gov/)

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
