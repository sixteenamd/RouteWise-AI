# Customer delivery deadlines

**Deliver by** is optional. The date means end of that day at the destination. RouteWise compares the shipment and deadline in calendar days. The existing synthetic model retains its service-calendar assumptions. A weekend or holiday is a valid requested date, and the request remains valid beyond the published weather forecast. RouteWise cannot infer a parcel’s acceptance time, same-day cutoff, or a carrier commitment from the information entered here.

The customer’s date is separate from the simulated service deadline used to train the delay classifier. The pinned duration bundle provides a point estimate and one calibrated interval width. It offers no validated distribution for arbitrary customer deadlines. For the deadline assessment, the lower bound is rounded down and the upper bound is rounded up to a calendar day. Synthetic stress testing shows that coverage can decline under disruption. The app derives no customer-deadline percentage from either model.

| Indicator | Rule |
| --- | --- |
| Likely to meet deadline | The entire modeled arrival window ends by the requested date, inclusive. |
| Uncertain | The modeled window begins by the date and ends afterward. |
| Unlikely to meet deadline | The modeled window begins after the date. |
| Insufficient evidence | A usable modeled arrival window is missing. |

Slack is the signed calendar-day difference between the end of the modeled window and the requested deadline. Cheapest and Balanced first find options whose windows end by the requested date. Cheapest compares complete compatible entered quotes or explicitly scoped published USPS retail estimates. Balanced uses comparable entered prices when complete, compatible USPS postage estimates when they cover the feasible set, or modeled duration and service-deadline risk when price evidence is incomplete. If no option is likely, the closest window alternatives remain visible. Fastest reports the shortest modeled duration and its deadline assessment. With no requested date, the previous ranking rules apply.

The date can be edited from either comparison screen. A change to the deadline keeps user-entered quotes and reranks the existing predictions. Saved decisions keep the selected date and the selected weather scenario’s arrival interval. My Shipments and Ask RouteWise use recorded destination-local delivery dates to identify missed deadlines. Missing dates remain unknown. Reusing a previous shipment carries its deadline forward when it remains on or after the new shipping date.

## Standard example

On December 8, 2026 the 90210 → 80202 shipment with 8 lb and 14 × 10 × 8 inches produced these clear-weather examples without entered prices. FedEx 2Day was fastest at about 2.3 modeled days, with an illustrative December 8–13 window.

| Requested window | Fastest assessment | Cheapest | Balanced |
| --- | --- | --- | --- |
| Same date or 1, 2 or 3 calendar days | Uncertain | No likely match | No likely match |
| 5 calendar days | Likely | No overall winner among feasible prices | FedEx 2Day, using modeled time and service risk |
| 7 or 14 calendar days | Likely | USPS Ground Advantage within published USPS evidence | FedEx 2Day |
| Unspecified | Original duration ranking | USPS Ground Advantage within published USPS evidence | FedEx 2Day |

An entered UPS or FedEx total and an educational USPS price range can appear side by side. They cannot establish a combined Cheapest result.

## Academic dataset v3 extension

The optional export appends columns to v2. It preserves the original 120,000 IDs, row order, prices, labels and outcomes. The 60,000 training, 30,000 calibration and 30,000 holdout assignments remain intact. The script uses the pinned model without training a replacement.

With seed 271828, each shipment’s deterministic draw uses only that seed and its existing ID. The offset distribution is 0, 1, 2, 3, 5, 7 or 14 calendar days with weights 4%, 8%, 13%, 21%, 25%, 19% and 10%. The offset is added to the acceptance date in the destination state capital’s IANA time zone, an explicit proxy for this academic dataset. Actual generated outcomes and carrier promises play no role in assigning the date. The model uses the existing acceptance-time features and the scenario’s synthetic weather. Actual outcomes only score the requested-deadline label.

For unresolved shipments, observing no delivery through the end of the requested day counts as a known miss. Records whose observation ended sooner remain unknown. The export has 74,013 met, 45,535 missed and 452 unknown synthetic deadlines. All requests and outcomes are generated.

| New field | Meaning |
| --- | --- |
| requested_delivery_date | Hypothetical destination-local deadline in ISO format. |
| requested_delivery_window_days | Calendar days from simulated acceptance to the requested date. |
| requested_deadline_met | 1 for delivery by the deadline, 0 for a known synthetic miss, blank when observation is insufficient. Outcome field. |
| delivery_slack_days | Requested date minus the end of the pinned model’s synthetic arrival interval. |
| deadline_feasibility | Interval-based label for the generated shipment and weather scenario. |
| deadline_generation_method | Versioned mechanism used to assign hypothetical dates. |
| deadline_assumed_timezone | State-capital IANA zone used for local timestamps in this simulation. |

The table evaluates the interval rule on the separately generated 2025 synthetic holdout. The model and interval rule were kept fixed. The final column counts synthetic deadlines met among the records labeled likely with known outcomes. The three-day likely group contains only two observations. These counts do not supply percentages for individual forecasts.

| Window (calendar days) | Holdout rows | Known outcomes | Synthetic deadlines met in likely group |
| --- | ---: | ---: | ---: |
| 0 | 1,336 | 1,336 | — |
| 1 | 2,474 | 2,474 | — |
| 2 | 3,960 | 3,960 | — |
| 3 | 6,271 | 6,271 | 2 / 2 |
| 5 | 7,429 | 7,429 | 2,338 / 2,504 |
| 7 | 5,650 | 5,650 | 4,087 / 4,284 |
| 14 | 2,880 | 2,767 | 2,767 / 2,767 |

## Reproduce

Use the project’s development requirements and an IANA time zone database (normally available on Linux). Two extension runs produced identical compressed output and manifests. [Hybrid shipping dataset](HYBRID_SHIPPING_DATA.md)

```bash
PYTHONPATH=. python scripts/build_hybrid_shipments.py --pricing-version 2 --output artifacts/v2 --seed 182071 --rows-per-year 30000
PYTHONPATH=. python scripts/build_deadline_extension.py --input artifacts/v2 --output artifacts/v3 --seed 271828
```

The v3 manifest records the parent digest, model digest, date-generation distribution, label counts and holdout counts. The package includes the generated sample and full compressed CSV. The data remains outside Git.
