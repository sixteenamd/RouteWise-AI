# Hybrid U.S. shipping dataset and educational prices

RouteWise uses three distinct kinds of evidence. USPS prices use a dated retail tariff and its applicable size fees. FedEx prices are rounded ranges derived from public retail publications. UPS prices are rounded historical references based on the verified 2025 retail guide. Separately, the simulation produces hypothetical delivery and delay outcomes. Saved user quotes stay in their own comparison groups.

## Price sources and scope

| Carrier | Edition or effective date | Evidence and limitations |
| --- | --- | --- |
| USPS | CSV worksheet revision September 14, 2026. Snapshot observed December 7, 2026. Current coverage ends before the January 17, 2027 published change. | Ground Advantage and Priority Mail zones 1–8, standard rectangular packages, published weight brackets and documented size fees. For a supplied verified zone the calculator can select its published cell. The linked public lookup returned a retirement page and the official Matrix has a separate order and license process, so the reference contains no verified zone for 90210 → 80202. Census distance is available as context and does not determine tariff zones. [USPS price tables](https://www.usps.com/business/prices.htm) · [USPS zone charts](https://postalpro.usps.com/operations/zone-charts) · [Next USPS change](https://www.federalregister.gov/documents/2026/11/19/2026-23595/domestic-competitive-products-pricing-and-mailing-standards-changes) |
| UPS | 2025 retail guide dated December 23, 2024. The current retail page returned HTTP 403 and the accessible official PDF is the older edition. | Ground and 2nd Day Air standard contiguous-U.S. tariffs. Historical transportation ranges are shown as a reference, with no extrapolation for inflation. The guide documents retail DIM divisor 166 and different historical residential fees by service. The range leaves live fuel, area, pickup and residential adjustments unresolved. It is excluded from cross-carrier Cheapest ranking. [UPS retail rates page](https://www.ups.com/us/en/support/shipping-support/shipping-costs-rates/retail-rates) · [Official historical guide, pp. 20, 74–77, 84–87](https://assets.ups.com/assets/resources/webcontent/en_US/retail_rates.pdf) |
| FedEx | 2026 retail workbook effective January 5, 2026, revised April 20, 2026. The checked revision is used from April 20 until the next workbook takes effect January 4, 2027. | Ground and 2Day for zones 2–8. The 2027 workbook covers a forward-looking educational scenario and is capped at the end of 2027 pending another review. Ground tables include standard residential, certain delivery-area, and fuel charges. Extended-area, pickup, optional and special charges remain unresolved. Postal distance alone does not assign a FedEx zone. [Rate change index](https://www.fedex.com/en-us/shipping/rate-changes.html) · [2026 retail guide](https://www.fedex.com/content/dam/fedex/us-united-states/services/FedEx_Retail_Rates_2026.pdf) · [2027 retail guide](https://www.fedex.com/content/dam/fedex/us-united-states/services/FedEx_Retail_Rates_2027.pdf) · [FedEx DIM policy](https://www.fedex.com/en-us/shipping/packaging/what-is-dimensional-weight.html) |

UPS and FedEx use the larger of rounded actual and dimensional weight. Published cells are aggregated across two dimensions, with billable-weight bands of 1–2, 3–5, 6–10, 11–20, 21–35, 36–50 and 51–70 lb, and zone groups of 2–4, 5–6 and 7–8. The envelope is rounded outward to $5 increments. This broadens the estimate deliberately. Actual all-in charges can fall outside the displayed range. A single service’s range is not a statistically calibrated interval. The application assumes ordinary drop-off with no address, account discount, delivery promise, optional services or carrier billing relationship. Personal versus Business does not establish whether the destination is residential or commercial. Standard list rates and negotiated rates are separate pricing tiers and are outside these retail profiles.

The source guides and the full UPS/FedEx tables are not bundled. The application reads aggregated profiles, and the offline extraction accepts the original public files from a local download. No redistribution license or permission for a public comparison deployment has been confirmed. Review the applicable terms before distributing carrier files, enabling commercial use, or publishing this comparison. [FedEx site terms](https://www.fedex.com/en-us/terms-of-use.html)

A supported shipment receives an estimated recommendation. Cheapest can name the lowest upper end within comparable USPS evidence, while explicitly ruling out an overall winner when dates, prices, fees or overlapping ranges prevent one. Comparable complete entered quotes have their own ranking. Fastest uses modeled duration. Balanced uses modeled duration and risk when complete comparable entered prices are unavailable.

## Reproduce the files

Run from the repository root using `requirements-dev.txt`. Normal app execution is offline for pricing. The full generated export is about 7 MB compressed and is kept out of Git.

```bash
PYTHONPATH=. python scripts/build_hybrid_shipments.py --output artifacts/hybrid --seed 182071 --rows-per-year 30000
PYTHONPATH=. python scripts/check_price_cells.py > artifacts/hybrid/price_audit.json
```

To independently rebuild the checked-in aggregate profiles, download the three pinned source documents into a local directory as `ups.pdf`, `fedex.xlsx`, and `fedex-2027.xlsx`. The source URLs and SHA-256 hashes are recorded in `scripts/build_carrier_rates.py`. Use Poppler `pdftotext` and `openpyxl` in the offline extraction environment. Originals and extracted exact UPS/FedEx cells stay local.

```bash
python scripts/build_carrier_rates.py /path/to/local/source-files
```

The manifest records hashes, row counts, seeds and evaluation for the generated and reference exports. The dataset generator uses chronological ordering, unique generated identifiers, a fixed second seed for ZIP assignment, nullable labels for censored outcomes, and explicit rate-snapshot dates. The sample CSV is the first 30 generated records.

## Reference tables

| Export | Row count | Columns |
| --- | ---: | --- |
| `usps_tariff_cells.csv` | 1,152 | `service`, `unit`, `weight_not_over` and `zone` identify the applicable cell. `cents` is the carrier value. `worksheet_date`, `observed_from` and `source` identify its edition and provenance. |
| `usps_size_fees.csv` | 6 | `service` and `fee_code` identify the nonstandard length or volume threshold. `cents`, `worksheet_date` and `source` give its published value and provenance. |
| `census_zcta_points.csv` | 33,144 | `zcta` is the Census ZIP Code Tabulation Area code. `latitude`, `longitude` are representative coordinates in degrees. `vintage` is the Census reference year and `source` is the dataset page. |
| `noaa_onset_priors.csv` | 1,760 | `state`, `month`, `hazard`, `fraction`, `years`, `source`. A fraction counts distinct reported event-onset days over the days in a calendar month in the two archived years. Coverage and reporting vary. These are retrospective state-level scenario priors, with no claim of point-in-time local weather or package exposure. |
| `carrier_derived_bounds.csv` | 126 | `carrier`, `service`, `band_ending_lb` and `zone_band_index` locate a modeled band. Zone band index 1, 2 and 3 maps to zones 2–4, 5–6 and 7–8, or 202–204, 205–206 and 207–208 for UPS 2nd Day Air. `low_cents` and `high_cents` are derived ranges. `source_revision` and `source` identify the underlying vintage. |
| `service_windows.csv` | 4 | `service`, `nominal_min_days`, `nominal_max_days`, `source`. These are published product windows. UPS uses the existing simulator assumptions; no UPS lane-specific promise is included. |
| `observed_holidays.csv` | 43 | `observed_date`, `calendar`, `source`. Dates are derived from pandas' U.S. federal holiday calendar with OPM listed as the federal calendar reference. Carriers can operate on different calendars. |

The NOAA priors rely on 69,887 and 75,593 raw archived event records from 2022 and 2023. Raw NOAA files stay separate. Fiscal years 2019–2020 PRC statistics already in `references/prc_service_performance.csv` describe the mail products named on each row. They are not parcel outcomes or targets for this dataset. USPS service standards inform nominal product windows and cannot supply delivery records. [NOAA archives](https://www.ncei.noaa.gov/access/storm-events-database/) · [Census ZCTAs](https://www.census.gov/programs-surveys/geography/guidance/geo-areas/zctas.html) · [USPS service standards](https://postalpro.usps.com/operations/service-standards) · [OPM holiday calendars](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/)

## Generated shipment data dictionary

| Columns | Meaning |
| --- | --- |
| `shipment_id`, `simulation_year`, `split` | Synthetic UUID, year of hypothetical acceptance, and chronological cohort. 2022–23 are train, 2024 calibration, and 2025 holdout. |
| `origin_country`, `destination_country` | Both US. |
| `origin_region`, `destination_region` | Two-letter state codes sampled from the 12-state simulator scope. |
| `origin_zip`, `destination_zip`, `zcta_distance_mi` | Generated ZCTA endpoint pair sampled within those states, plus rounded straight-line reference distance in miles. Import ZIP fields as strings for leading zeros. These are not personal addresses or tracked routes. |
| `carrier`, `service` | One of the six catalog profiles. These codes describe a scenario. |
| `weight_oz`, `length_in`, `width_in`, `height_in` | Generated package mass in ounces and three dimensions in inches. |
| `accepted_at`, `promised_at`, `promise_recorded_at` | Simulated UTC acceptance, original deadline and earlier cutoff. Only the simulated planned deadline was available to the modeled scenario at acceptance. |
| `weather_scenario`, `holiday_pressure` | A generated hazard category informed by NOAA aggregate priors, and the existing simulator’s holiday and seasonal pressure indicator. |
| `delivered_at`, `observed_at`, `status` | Simulated UTC outcome timestamps and delivered, censored or undelivered status. A missing delivery timestamp stays missing. |
| `duration_days`, `deadline_missed` | Simulated acceptance-to-delivery days and 0/1 missed deadline, both available only for delivered scenarios. Outcomes and observation data belong on the label side of a training pipeline. |
| `price_snapshot_date`, `price_low_cents`, `price_high_cents`, `pricing_basis`, `price_source_revision` | Metadata from a separate December 7, 2026 pricing snapshot applied to the hypothetical package. It is deliberately after the scenario years, so it must be excluded from historical model features and is not a historical paid fare. Blank amounts indicate unsupported inputs. |

## Validation

The full export produced 120,000 generated shipments. There are 115,245 modeled deliveries, 3,643 censored and 1,112 undelivered records. Twelve scenarios could not be priced under the supported geometry rules. The remaining rows include dated price evidence, with UPS historical references kept distinct. No actual parcel records were used.

Across 15 independently read tariff cells, the correct tested cell was inside each published or modeled range. Mean error to the nearest interval edge was $0.00, and mean absolute midpoint error was $3.30. All six deliberately unsupported cases were rejected. These checks used supplied test zones and compare tariff values alone. They do not measure quote accuracy, total paid, or exact zones for the sample lane.

The larger dataset changes pricing context and adds ZIP proxies. It supplies no new observed delivery labels or measured lane outcomes. This PR therefore reuses the pinned model and tests it on separately seeded scenarios rather than replacing it. The ordinary and stressed cohorts use 30,000 generated 2025 scenarios each. Stress increases the weather effect to 1.7×, the random disruption probability to 22%, and the fixed slowdown to 0.5 days. Only delivered rows have duration and delay labels.

| Metric | Independent synthetic holdout | Independent synthetic stress |
| --- | ---: | ---: |
| Delivered cases evaluated | 28,837 | 28,801 |
| Duration MAE | 0.932 days | 1.475 days |
| Planned-duration baseline MAE | 1.054 days | 1.557 days |
| Duration RMSE | 1.283 days | 2.019 days |
| Interval coverage | 89.0% | 74.2% |
| Delay Brier score | 0.148 | 0.279 |
| Historical simulated late-rate baseline Brier | 0.196 | 0.334 |
| Delay average precision | 0.639 | 0.860 |
| Simulated late rate | 26.9% | 56.1% |

The late class gets much more common under stress, so average precision across the two cohorts has a different baseline. Meanwhile, interval coverage and Brier score worsen under the altered assumptions. These data support evaluation of the simulator and software. Real-world accuracy remains unknown until shipment outcomes and point-in-time predictors can be obtained and independently evaluated.

### Experimental refit on 120,000 scenarios

An offline comparison also reused the existing training pipeline with seed 182071, 30,000 rows per year, and `public_profile=true`. The trainer fitted on 2022, calibrated on 2023, compared duration models on 2024, and opened 2025 holdout after selection. This experiment uses the trainer’s existing cohorts. The export’s `split` column remains a suggested alternative for future experiments. Price fields and new ZIP fields were excluded from model features.

Ridge had 0.917 days selection MAE, compared with 0.927 for the random forest. The candidate used ridge for duration and the existing calibrated logistic pipeline for delay. On the synthetic holdout, duration MAE was 0.931 days, interval coverage was 89.5%, delay Brier was 0.147, and average precision was 0.644. These are close to the results from the pinned bundle on the same ordinary holdout.

The trainer’s separate, more severe stress cohort used 1.8× weather, 24% disruption and 1.4 days of additional slowdown. Candidate MAE rose to 2.552 days and interval coverage fell to 46.7%. Its delay Brier score of 0.480 was worse than the 0.475 training late-rate baseline. The current app bundle remains in use. The offline refit report can be shared with the dataset without distributing the model artifact.

```bash
printf '%s\n' '{"seed":182071,"rows_per_period":30000,"public_profile":true}' > artifacts/hybrid/training_config.json
python -m src.us_simulation.train artifacts/hybrid-refit --config artifacts/hybrid/training_config.json
```
