# Estimated Carrier Network Route

This route is a geographic estimate based on publicly documented carrier facilities and available transportation-network data. It is not a carrier-confirmed itinerary or live shipment tracking information. Route visualization does not affect RouteWise predictions or recommendations.

## Public source audit

Snapshot retrieved December 9, 2026 UTC. The reference files contain public site names, addresses and approximate coordinates. They contain no customer shipments, tracking data, permit outcomes or personal contact records.

| Source | Access and scope | Use |
| --- | --- | --- |
| [USPS PostalPro service hubs](https://postalpro.usps.com/operations/service-hubs-and-facilities) and [Facility File](https://postalpro.usps.com/service-hubs-and-facilities/facilityfile) | Downloadable workbook. Its internal modification date is March 7, 2019. It includes retail, third-party and operational sites, without coordinates. | Selected processing, network distribution and airport mail records in major metros. Kept usable Census street matches and excluded retail, known third-party sites, ambiguous matches and duplicates. The inputs include factual extracts. |
| [USPS owned facilities](https://about.usps.com/who/legal/foia/owned-facilities.htm) and [USPS leased facilities](https://about.usps.com/who/legal/foia/leased-facilities.htm) | Both supplied FOIA URLs returned USPS 404 pages. Ownership and lease status alone cannot establish a processing role. | Excluded. |
| HIFLD federal [UPS](https://catalog.data.gov/dataset/ups-facilities), [FedEx](https://catalog.data.gov/dataset/fedex-facilities) and [USPS](https://catalog.data.gov/dataset/usps-facilities) | The DHS catalog lists U.S. government works and an October 2022 metadata update. All three machine-readable distribution lists are empty, and the original ArcGIS services checked were inaccessible. | Excluded. Publication dates, classifications, geocodes and coverage could not be verified. |
| [U.S. EPA ECHO web services](https://echo.epa.gov/tools/web-services) and [Facility Registry Service](https://www.epa.gov/frs) | Facility searches and mapped locators are public. EPA aggregates records and a permit does not establish current operations. [EPA reuse and disclaimers](https://www.epa.gov/web-policies-and-procedures/epa-disclaimers) | Used public company, facility, address and coordinate fields for sites with apparent parcel-processing or cargo roles. |
| [U.S. Census geocoder](https://geocoding.geo.census.gov/geocoder/) | Public address-range coordinates from the Public_AR_Current benchmark. Coordinates can differ from loading entrances. Postal facility ZIPs can differ from the street ZIP. | Matched public facility addresses. Where exact matches were unavailable, retained EPA points with published accuracy of 150 m or better or a reviewed matching street alias. |
| [Memphis-Shelby County Airport Authority](https://flymemphis.com/) | Identifies the FedEx World Hub at MEM. Airport-level evidence alone cannot place a particular facility marker. | Context only. No airport-center substitute added. Official carrier and airport pages that returned errors, redirected to general pages or lacked a suitable site match contributed no records. |
| [OpenStreetMap](https://www.openstreetmap.org/) and [ODbL](https://www.openstreetmap.org/copyright) | The public Overpass facility queries returned service errors or access restrictions. OSM cargo/warehouse tags would still need carrier and role checks. | Supplies road-network data through OSRM. No OSM facility rows were used. |

ECHO candidate selections used get_facilities, get_qid and get_map, joined on EPA registry ID. Queries used UPS and United Parcel Service, FedEx Ground and Federal Express, and USPS and US Postal Service. The UPS and FedEx review covered AZ, CA, CO, GA, IL, KY, NJ, NY, PA, TN, TX, UT and WA. The USPS ECHO searches were nationwide. Archived PostalPro candidates were filtered to major metros with explicit processing, distribution or airport mail categories before geocoding. A small number of named FedEx Ground operating locations used directory/permit evidence where the listing describes a named ground facility or annex. Airport records require explicit air/cargo evidence. Retail, access points, collection sites, freight-only sites, parking and construction records, and uncertain locations were excluded. The versioned input CSVs are curated factual extracts from those sources.

## Facility snapshot v1

| Carrier | Facilities | State coverage | Air gateways |
| --- | ---: | ---: | ---: |
| USPS | 103 | 32 states and DC | 7 |
| UPS | 33 | 9 states | 3 |
| FedEx | 13 | 6 states | 2 |

Role and transportation flags describe plausible geographic use. They provide no assurance of current operations, use by a particular service, or any real shipment itinerary. Many regions, especially rural areas, have partial or no coverage. The strongest cross-carrier coverage is in Southern California and the Colorado Front Range. The snapshot includes exact jurisdiction lists and SHA-256 digests for the input extracts. [Facility snapshot](references/carrier_route_facilities_v1.json)

To rebuild the map’s independent facility dataset byte-for-byte from the pinned inputs:

~~~bash
python -m scripts.build_carrier_route_facilities --output /tmp/carrier_route_facilities_v1.json
cmp references/carrier_route_facilities_v1.json /tmp/carrier_route_facilities_v1.json
~~~

New source releases should retain source IDs, names, source/retrieval dates, coordinate provenance and the reviewed role mapping. Revalidate alias or conflicting street matches before rebuilding. Deduplication checks IDs, carrier, proximity, normalized address, name and ZIP. The builder favors ECHO locators over archived directory duplicates, and exact street geocodes over lower-quality locators within each source. Facility and road data are separate from all model training and academic datasets.

## Route method and road cache

The app starts with the existing Census ZIP-area points. For surface routes of at least 65 miles, it tests up to six eligible same-carrier facilities within 85 miles of each endpoint. It requires both endpoint legs to total at most 45% of the direct distance and limits the inferred route to a 20% detour before considering an intermediate hub. Trips of 800 miles or more may add one in-corridor facility under tighter detour and progress constraints. The endpoint and hub choices are deterministic.

Expedited services can show a hypothetical air link for trips of at least 700 miles with documented air facilities near both ZIP areas. Users can select a surface-only scenario. Connections infer no flights, schedules, capacity or confirmed lanes. Local, same-ZIP, rural and invalid-coordinate cases have explicit fallbacks. Carrier route inference is limited to the contiguous U.S.

OSRM and FOSSGIS supplied seven cached automobile segments for the public Beverly Hills 90210 → Denver 80202 demo. They include the three ground routes and the four surface legs of two hypothetical air scenarios. The cache validates path shape, endpoint and waypoint snaps, and mileage consistency before simplifying the returned polyline for display. Matching requires the same ordered waypoints. When there is no path in the cache, the map shows schematic connectors. Reverse routes need their own cache entry because road direction matters. Automobile distances can omit commercial vehicle restrictions. The basemap’s Natural Earth roads supply background context only. [OSRM route API](https://project-osrm.org/docs/v5.24.0/api/) · [FOSSGIS endpoint](https://routing.openstreetmap.de/about.html)

The app reads the committed cache and makes no OSRM requests. To refresh the fixed public demo lane only, a maintainer can run the command below after reviewing provider requirements. The script sends geographic coordinates only, identifies RouteWise, uses one connection, waits at least 1.1 seconds between requests, sets an eight-second timeout and skips already cached paths. Failures leave the schematic fallback available. [FOSSGIS usage policy](https://www.fossgis.de/arbeitsgruppen/osm-server/nutzungsbedingungen/)

~~~bash
python -m scripts.cache_carrier_route_roads --fetch --output /tmp/carrier_route_roads_v1.json
~~~

Review refreshed paths before committing them. A road-network refresh updates the snapshot to whatever the service currently uses, so it is not a byte-for-byte reproduction. Use the committed cache for repeatable offline demos. Nationwide offline routing would require a network extract, graph preparation and a separate routing engine. The pinned cache adds no heavy graph or required service to Streamlit Community Cloud.

The road cache is OpenStreetMap-derived data made available under the ODbL. Data © OpenStreetMap contributors. [OpenStreetMap attribution](https://www.openstreetmap.org/copyright) · [ODbL 1.0](https://opendatacommons.org/licenses/odbl/) · [Fix the map](https://www.openstreetmap.org/fixthemap)

## Deploy and present

Use the current Streamlit entry point and dependencies. The map needs no new secrets, startup downloads or configuration. After an approved merge, verify it in the existing private deployment. In Shipment Planner, use the Beverly Hills → Denver demo. In Delivery Dashboard, switch the map service among UPS Ground, USPS Ground Advantage and FedEx Ground. Open **Route facilities, sources & methodology** to show the site records, then switch to FedEx 2Day to show its hypothetical leg. Try a different ZIP lane to demonstrate the schematic fallback. Keep the disclosure and attribution visible. NWS warnings and NOAA radar remain independent of the drawn route.
