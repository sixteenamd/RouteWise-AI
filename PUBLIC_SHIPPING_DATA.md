# RouteWise AI public-data shipping reference v1

The expanded pricing snapshots and dataset are documented in [Hybrid U.S. shipping data](HYBRID_SHIPPING_DATA.md). The report below describes the original `shipping_v1` model inputs.

The educational dashboard evaluates hypothetical U.S. shipments. Current NWS observations and published retail price inputs appear alongside simulated outcomes. The bundled models have no individual carrier outcome data or real-world validation.

## Sources and reuse

| Source | Version and use | Limits |
| --- | --- | --- |
| [USPS published prices](https://www.usps.com/business/prices.htm) | Two USPS Notice 123 companion retail CSVs, worksheet header September 14, 2026, retrieved December 7, 2026. Extracted standard zoned Ground Advantage and Priority Mail numbers and size fees. | The Postal Explorer Notice 123 HTML and archive did not load; the USPS prices index links the acquired tables directly. Revision date and in-force date differ in meaning. The app uses the observed schedule from acquisition and stops before the [next published change on January 17, 2027](https://www.federalregister.gov/documents/2026/11/19/2026-23595/domestic-competitive-products-pricing-and-mailing-standards-changes). A revised USPS schedule must be acquired and checked to extend coverage. |
| [USPS Ground Advantage](https://www.usps.com/ship/ground-advantage.htm), [Priority Mail](https://www.usps.com/ship/priority-mail.htm), [USPS service standards](https://postalpro.usps.com/operations/service-standards) | Verified public descriptions on December 7, 2026. Nominal 2–5 and 2–3 day product windows and standard rectangular DIM/fee rules. | These are public product facts. The app does not infer an official route-specific date, guarantee or station cutoff. |
| [FedEx Ground](https://www.fedex.com/en-us/shipping/ground.html), [FedEx 2Day](https://www.fedex.com/en-us/shipping/2-day-shipping.html), [FedEx rates](https://www.fedex.com/en-us/shipping/rate-changes.html) | Verified public 1–5 and 2 business-day product descriptions. Acquired 2026 U.S. retail guide for feasibility review. | Pricing tables are absent from the app. The [FedEx terms](https://www.fedex.com/en-us/terms-of-use.html) restrict automated collection and third-party use of site content. No rate-book redistribution or commercial usage rights are presumed. |
| [UPS rates and zones](https://www.ups.com/us/en/support/shipping-support/shipping-costs-rates) | UPS retail/zone documentation returned HTTP 403 from the cloud environment. UPS Ground and 2nd Day Air retain the prior simulator assumptions. | RouteWise has no verified UPS rate inputs or redistribution permission. The comparison has a calculator link and user-entered quote workflow. |
| [NOAA/NCEI Storm Events](https://www.ncei.noaa.gov/stormevents/) · [bulk files](https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/) | Calendar years 2022–2023, both files revised November 19, 2026. Parsed 69,887 and 75,593 rows. Commit contains only derived onset-day fractions by state, month and event group. | U.S. government data used with attribution. Archived incidents can be revised, reporting varies, and endpoints may be far from the events. These are retrospectively compiled seasonal priors fixed across simulations, not point-in-time parcel weather or causality data. |
| [Census Gazetteer Files](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html) and [2020 ZCTA relationship files](https://www.census.gov/geographies/reference-files/time-series/geo/relationship-files.2020.html) | Public 2020 ZIP Code Tabulation Area representative points, and existing public state-overlap table. Used for NWS endpoints and U.S. geographic coverage. | A 2020 ZCTA approximates a ZIP area. It gives neither deliverability nor the actual ZIP3 postal zone or carrier route. |
| [NWS API](https://www.weather.gov/documentation/services-web-api) | Official active state alerts plus endpoint point/grid forecasts, queried on shipment analysis and cached for five minutes. | Weather uses rounded Census points, with no ZIP string, address or tracking number sent. Forecasts cover available periods on the shipping date. State alerts are current and can expire before shipment. There is no corridor forecast or live weather adjustment to the model. |
| [5 U.S.C. § 6103](https://www.law.cornell.edu/uscode/text/5/6103), [PRC service performance dashboard](https://www.prc.gov/dash-deploy/) | The simulator uses pandas’ federal holiday calendar as a public calendar proxy. The existing FY2019–2020 USPS Market Dominant series stays in Industry Research. | The calendar does not establish carrier-specific hours. No comparable ground-parcel outcomes for these six services were acquired. PRC figures are excluded from training and ranking. |

Version 1 uses named facts from public product pages and numerical government source rows. Company logos, full carrier guides, raw NOAA records, paid APIs, and carrier credentials are absent from the release.

## Prices and ranking

USPS retail estimates cover standard rectangular Ground Advantage and Priority Mail parcels with known contiguous-U.S. ZIP areas and a shipping date inside the supported snapshot. The engine rounds dimensions up, applies USPS dimensional weight above 1,728 cubic inches using a divisor of 139, rounds billable weight to the published rate bracket, and adds the published length and volume fees covering the dimensions. The app excludes special handling, optional services, oversized parcels, account rates, and changing rates it cannot verify.

The actual USPS zone was unavailable. Each displayed range is the lowest through the highest normal retail rate in zones 1–8, plus applicable size fees. It is an estimate, not a carrier quote or guarantee. For example, an ordinary 8 lb parcel with packed dimensions 14 × 10 × 8 in spans **$15.40–$34.55** for Ground Advantage and **$17.05–$53.80** for Priority Mail. Automated tests checked twelve weight/zone results against the separately acquired official XLSX workbooks (MAE $0.00 against those cells), plus fee, weight, geography and date boundaries. This measures implementation agreement with the table. It supplies no checkout error estimate. A zone-specific calculator comparison was unavailable from the cloud.

Cheapest compares entered quotes within groups that share pickup or drop-off and destination conditions. An eligible singleton stays visible even when no peer can be ranked against it. USPS retail ranges are shown separately and ordered by upper bound, then lower bound. Overlapping ranges can change the actual cheapest option. When entered quotes and USPS ranges are the only evidence for different services, the app shows both and withholds an overall Cheapest recommendation. Services with missing prices stay visible. Fastest uses the shortest clear-scenario duration. Balanced compares normalized duration and modeled miss risk and includes a price term only when all eligible modeled services have comparable user-entered totals. Published estimates never count as actual payments.

## Synthetic modeling

The simulator keeps the original 12-state coverage, parcel limits and 2022–2025 scenario calendar. It interpolates within the published nominal service windows using the existing state-to-state distance proxy. Remaining UPS transit assumptions, holiday congestion, weather disruption sizes, handler noise, and unresolved outcomes are explicit educational rules. The weather sampling uses 55% of the prior hypothetical distribution and 45% of an endpoint state-month blend. The blend uses the larger of the two onset-day fractions for each NOAA scenario group and caps summed non-clear mass at 55%. The training code never uses current NWS data.

Seed 4219 generated 16,000 synthetic parcels, including 15,402 delivered, 116 undelivered and 482 censored. The 2022 fit, 2023 calibration, 2024 model selection, and 2025 holdout are chronological. The holdout contains 3,851 delivered synthetic parcels, with 1,039 synthetic deadline misses. Ridge beat the random forest on selection (0.889 vs 0.938 days MAE), and the delay classifier uses logistic regression with held-out sigmoid calibration. The stress test uses seed 4220 and 3,845 delivered scenarios with 1.8× weather penalties, a 1.4-day extra handling delay and a 24% disruption chance. The prior and new bundles were evaluated on the same new input features, targets, and examples. This measures transfer to the revised generator, not real-world validity.

| Synthetic cohort | Bundle | Duration MAE / RMSE (days) | Nominal interval coverage | Delay Brier |
| --- | --- | --- | --- | --- |
| Normal holdout | Prior | 0.930 / 1.279 | 89.8% | 0.1491 |
| Normal holdout | New | 0.921 / 1.276 | 89.6% | 0.1476 |
| Stress | Prior | 2.540 / 3.026 | 47.0% | 0.4984 |
| Stress | New | 2.538 / 3.028 | 46.0% | 0.4933 |

The new fit makes nominal timing and seasonal sampling more traceable. The paired metric gains are small, stress interval coverage falls slightly, and stress Brier remains worse than the constant-rate baseline (0.4762). The simulation does not support a claim of robust or accurate real-world carrier predictions. The older research lab and artifacts remain available.

## Reproduction

Download the files named by the URLs in `references/shipping_v1.json` as `ga.csv`, `pm.csv`, `noaa2022`, `noaa2023`, and `gazetteer`, optionally compare their SHA-256 hashes, then run:

```sh
PYTHONPATH=. python scripts/build_shipping_reference.py /path/to/downloads
python -m src.us_simulation.train models/us_simulation_public --public-profile
```

Track sources and hashes with a reference update, validate eligibility/fees and effective window, and review resulting Skops types and synthetic metrics before pinning a new bundle digest. The prior Simulation Lab uses its original pinned artifact.

## Review checklist

Use `90210 → 80202`, 8 lb, 14 × 10 × 8 in, and a date inside the snapshot. Analyze once, verify the six KPI cards, choose Cheapest to compare USPS ranges, inspect both endpoint weather cards and all five chart scenarios, save a decision, and ask for the pricing method or current weather. Verify the saved decision in My Shipments and confirm the price estimate never counts as actual spend. App deployment and private sharing are outside this change.
