# RouteWise educational pricing v2

## Evidence and calculation

- **USPS.** PostalPro defines non-local zones by straight-line distance between USPS ZIP3 centroids and documents exceptions. Use mean Census ZCTA points as ZIP3 proxies, with each group’s maximum representative-point radius plus a 15-mile allowance. A range crossing a threshold keeps all candidate zones. This is geographic evidence for an estimate, with no official ZIP3 coordinate data or matrix confirmation. Military prefixes and missing geometry fall back to unknown-zone pricing. USPS Ground Advantage and Priority Mail preserve their dated retail tariff, ounce versus pound brackets, DIM threshold, and known size fees. [PostalPro zone charts](https://postalpro.usps.com/operations/zone-charts) · [ZIP3 method and exceptions](https://postalpro.usps.com/national-zone-charts-matrix/ZoneChartsMatrixTechnicalGuide)
- **FedEx.** The public Find Zones form was manually inspected for nine directed ZIP pairs on December 8, 2026, checking Ground and Express separately. The verified snapshot is used only for the December 7 benchmark through the January 4, 2027 rate change. Other lanes and future dates keep an unknown zone. Both 2026 and 2027 pricing snapshots are dated. The independently checked 9 lb zone 5 tariff cells are kept as a small sample excerpt. Broader coverage uses outward-rounded summaries for the exact billable pound, across either the applicable zone group or the national tariff columns. [Find Zones](https://www.fedex.com/ratetools/RateToolsMain.do?method=SetupFindZones) · [Official rates and supplements](https://www.fedex.com/en-us/shipping/rate-changes.html)
- **UPS.** The official current retail rate and zone lookups did not provide a usable current schedule or chart in this environment. The accessible official retail guide is the 2025 edition dated December 23, 2024. UPS uses exact-weight historical statistics and its own zone columns (2–8 for Ground, 202–208 for 2nd Day Air). Unknown UPS zones stay unknown. The historical prices cannot establish current UPS totals. The UPS guide describes retail DIM divisor 166 and a dated residential fee for Air, but there is no current fee/lane evidence. No Daily Rates or account rates substitute for retail. [UPS retail schedules](https://www.ups.com/us/en/support/shipping-support/shipping-costs-rates/retail-rates) · [Historical retail guide](https://assets.ups.com/assets/resources/webcontent/en_US/retail_rates.pdf)
- **Bounds and fees.** For an exact source cell, use the cell plus applicable published fees. For plausible USPS candidates, use the median of their tariff cells and show the range. For UPS and FedEx summaries, use the median across plausible grouped columns at the exact billable pound, with dollar-rounded bounds and center. FedEx Ground’s retail table already includes standard residential, listed delivery-area, and fuel charges. Extended areas, special handling, pickup, optional services and seasonal surcharges can add charges. FedEx 2Day and historical UPS use transportation base figures with applicable additional charges unresolved. No unverified surcharge is added. Sender’s Personal/Business setting does not establish destination type. [FedEx rate guide](https://www.fedex.com/content/dam/fedex/us-united-states/services/FedEx_Retail_Rates_2026.pdf)
- **Estimated ranking.** The dashboard shows a separate Balanced result for compatible USPS retail postage when there are no eligible matched entered prices. Scores use 50% min-max cost over published bounds, 30% min-max modeled time, and 20% modeled risk. Sensitivity considers the leader at its upper bound against each rival at its lower bound using fixed normalization. Cheapest can identify the lowest estimated USPS postage within that group. Different carrier vintages, omitted charges and entered quotes preclude a cross-carrier price conclusion. Existing entered-quote checks and the main cross-carrier duration/risk result remain available.

## Validation on the sample parcel

90210 → 80202, 8 lb, 14 × 10 × 8 in, December 2026 retail evidence.

| Service | V1 | V2 central | V2 bound or published cell | Zone |
| --- | --- | --- | --- | --- |
| USPS Ground Advantage | $15.40–$34.55 | $21.80 | $21.80 for estimated zone 5 | Estimated 5 |
| USPS Priority Mail | $17.05–$53.80 | $28.50 | $28.50 for estimated zone 5 | Estimated 5 |
| UPS Ground | $10–$40 | $23 | $15–$32 historical | Unknown |
| UPS 2nd Day Air | $25–$110 | $59 | $29–$92 historical | Unknown |
| FedEx Ground | $15–$40 | $26.24 | $26.24 before unresolved extras | Confirmed 5 |
| FedEx 2Day | $30–$135 | $76.95 | $76.95 before unresolved extras | Confirmed 5 |

The 87-case audit spans 9 manual FedEx lane checks at three package sizes, ten additional carrier tariff checks at supplied zones, ZIP-prefix threshold cases, two address assumptions, a schedule transition, and unsupported inputs. Across paired cases, mean tariff range width fell from $73.63 to $8.25 with a median revised width of $4.00. The mix includes higher DIM prices and independently supplied test zones. All 64 independently checked tariff values fell within their test range. Central estimate MAE was $3.70 and MAPE was 6.76%. Coverage was 55/58 FedEx, 20/21 USPS, and 6/8 UPS. Six invalid or unsupported cases were rejected. This is tariff-cell agreement. It does not measure checkout-price accuracy or any live carrier fee coverage. UPS remains above the width targets for the sample because a current lookup could not be verified.

## Reproduce and audit

```bash
python scripts/build_precision_profiles.py /path/to/pinned-carrier-files
PYTHONPATH=. python scripts/build_hybrid_shipments.py --output artifacts/hybrid-v2 --seed 182071 --rows-per-year 30000 --pricing-version 2
PYTHONPATH=. python scripts/audit_precision.py --csv artifacts/hybrid-v2/pricing-cases.csv > artifacts/hybrid-v2/pricing-audit.json
```

The profile builder uses the same pinned UPS and FedEx inputs, `openpyxl` and `pdftotext`, as [the v1 builder](HYBRID_SHIPPING_DATA.md). The original guides and full exact rate tables stay local. The new profiles store rounded grouped summaries. Leaving off `--pricing-version 2` regenerates the academic v1 export. The 120,000 generated shipments, target outcomes, weather assumptions, and trained models retain their original seed and configuration.

## Dataset v2 dictionary additions

All [v1 columns](HYBRID_SHIPPING_DATA.md#generated-shipment-data-dictionary) retain their meaning. Price ranges now use v2 methodology when explicitly selected. Price metadata uses the fixed December 7, 2026 benchmark, which must stay outside historical prediction features.

| Column | Meaning |
| --- | --- |
| `price_central_cents` | Central educational USD price in cents. Empty for unsupported pricing. |
| `estimated_carrier_zone` | Single zone when supported by the evidence. Use the evidence field to distinguish a checked zone from a geographic estimate. |
| `plausible_zones` | Slash-delimited pricing columns used to build bounds. A confirmed FedEx zone may still price from an aggregate group. |
| `zone_evidence` | Confirmed, estimated, plausible, or unknown. Blank for unsupported pricing. The nine manually checked FedEx lanes are distinct from the randomly sampled dataset; none occurred in the v2 rows. |
| `billable_weight`, `billable_weight_unit` | Applicable tariff bracket value and unit (lb or oz). |
| `zone_source`, `zone_checked_on` | Official zone method or tool, plus observation date when a specific zone was checked. |
| `fees_included`, `fees_excluded` | Qualitative charge coverage. An excluded or unresolved fee can change checkout cost. |
| `price_source_revision`, `pricing_basis` | Rate schedule version and evidence family, including historical retail profiles. |

The v2 manifest records 19,095 single estimated USPS zones, 21,019 USPS multi-zone cases, 79,874 priced rows with unknown zones, and 12 unsupported rows. The base U.S. public-data references and 120,000 generated outcomes remain separate from the pricing audit.
