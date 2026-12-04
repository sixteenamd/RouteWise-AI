# U.S. parcel delivery prediction

RouteWise has **zero verified, usable U.S. parcel records with both an original delivery deadline and an actual delivery event**. The U.S. Delivery Prediction section in ML Predictions shows availability and data requirements only. Amazon routing and the separately labeled synthetic lab are independent research views. The operational prediction view does not import parcel data, fit models, load real U.S. parcel artifacts, or contact external services.

## Acquire records at no cost

1. Contact the university mailroom, central shipping operation, or campus bookstore. Ask for a small schema pilot from an approved custodian with access to both carrier acceptance and delivery events. Work through the department's data-sharing and research review process.
2. Ask a willing U.S. merchant already using ShipStation or a similar shipping tool. The partner should extract and join its own authorized records, decide whether their platform terms allow research use, and transfer only de-identified fields.
3. Ask a regional fulfillment provider or third-party logistics partner with a multi-carrier event warehouse and immutable promise snapshots. This route may yield more complete event data and wider coverage, subject to customer permissions.

### ShipStation evidence

The shipment export field guide documents Ship Date, carrier, service, destination geography, package fields, delivered status, and a Delivery Date for delivered shipments. The tracker status date is the latest tracking message date. For acceptance, obtain a verified first physical carrier acceptance or pickup event from authorized tracking history or a partner's event warehouse. Ship Date can be edited and is unsuitable as evidence of carrier handoff. Origin may require the package detail report or the partner's shipping-location lookup. [Shipment record exports](https://help.shipstation.com/hc/en-us/articles/360026191452-Export-Shipment-Records) · [Package detail report](https://help.shipstation.com/hc/en-us/articles/360035906271-Package-Level-Detail-Report) · [Edit Ship Date](https://help.shipstation.com/hc/en-us/articles/360046358412-How-do-I-change-the-Ship-Date-for-a-shipment)

Carrier Performance documents aggregate comparisons between confirmed deliveries and carrier estimates captured at label creation. This establishes the dashboard's definition. It does not establish an export of row-level original estimates, acceptance scans, or immutable timestamp history. Ask the account owner to check their existing entitlements and whether a permitted export exposes those fields. Require an original source record and timestamp, plus stable one-to-one joins made by the partner before identifiers are removed. If only a date is known, the partner must document whether there is a valid end-of-day local commitment and an unambiguous time zone before converting it. If only an original **estimate** is available, keep it as a separately defined estimate-miss research target for future review. The current contract requires an original delivery deadline. A current or revised ETA, service standard, dashboard aggregate, and carrier guarantee are distinct concepts. [Carrier Performance dashboard](https://help.shipstation.com/hc/en-us/articles/50927892108827-Carrier-Performance-Dashboard-Overview) · [Shipment details](https://help.shipstation.com/hc/en-us/articles/360026190952-Shipment-Records-Details)

### Request to send

> Would your team be willing to share an authorized, de-identified sample of domestic U.S. single-parcel shipments for our university research project? We need carrier and service, origin and destination states, first physical carrier acceptance, actual delivery if known, shipment status, and when the outcome or status was observed. If available, please include the original delivery deadline, when it was first recorded, and how it was captured. Package weight and dimensions are optional. Please include undelivered and unresolved parcels from the same period so we can measure missing outcomes. Please join records internally and replace each parcel's identifier with a random ID. Remove names, addresses, full ZIPs, tracking numbers, account and order identifiers, and notes. We can start by reviewing the field list and provenance before arranging a small approved transfer. We will keep raw data out of GitHub and agree on permitted use, access and retention before transfer.

## Local export contract

One record per parcel. Join and deduplicate on the partner side before replacing the row identifier. Obtain a recorded data-use agreement and document export date, source version, field semantics, timezone conversion, promise type, event availability and whether enrollment includes unresolved shipments. Keep the export, mapping, evaluation and artifacts on a restricted machine outside the checkout or under ignored `data/` and `artifacts/`. No partner data belongs in CI, logs or Streamlit uploads.

| Canonical field | Meaning |
| --- | --- |
| `shipment_id` | Dedicated random UUID v4, consistent for overlapping extracts. Never transform a tracking number directly into a UUID. |
| `origin_country`, `destination_country` | `US` for both ends. |
| `origin_region`, `destination_region` | Two-letter U.S. state/DC codes. Initial scope is the 50 states and DC, single parcel only. |
| `carrier`, `service` | Controlled codes from `SERVICES` in `src/us_prediction/ingest.py`. Normalize from the partner's service catalog and retain that version separately. |
| `accepted_at` | Physical carrier handoff/acceptance, the prediction cutoff. |
| `status` | `delivered`, `undelivered`, or `censored` (unresolved at observation cutoff). |
| `delivered_at` | Actual confirmed delivery event, required when delivered and omitted otherwise. |
| `observed_at` | When the partner first had the confirmed outcome for delivered parcels. For unresolved parcels, use the time at which the reported status was verified. |
| `promised_at`, `promise_recorded_at` | Original shipment-specific deadline and its original recording timestamp. Both required for delay eligibility. |
| `weight_oz`, `length_in`, `width_in`, `height_in` | Optional positive measurements known by acceptance. |

Use ISO datetimes with explicit offsets in CSV, or timezone-aware datetime columns in Parquet. Mapping is a JSON object from canonical field to external column, e.g. `{"accepted_at":"first_scan","weight_oz":"pkg_oz"}`. The audit prints aggregate counts only. Recognized sensitive headers cause rejection, unrecognized fields are discarded, and allowed fields are typed and constrained. These checks supplement partner-side de-identification and provenance review. The intake cannot establish that a UUID was randomly generated or that a timestamp really came from an original event record.

```sh
python -m pip install -r requirements.txt
python -m src.us_prediction audit /private/approved/shipments.parquet --mapping /private/approved/mapping.json
python -m src.us_prediction train /private/approved/shipments.parquet \
  --mapping /private/approved/mapping.json --confirm-permissioned-data \
  --calibration-start "${CALIBRATION_START}" --holdout-start "${HOLDOUT_START}" \
  --holdout-end "${HOLDOUT_END}" --observed-through "${OBSERVED_THROUGH}" \
  --output artifacts/us-parcel-first-run
```

Choose the UTC cutoff timestamps using cohort completeness and the available time span before evaluating model performance. The command requires a new, private output directory. Do not use a partial status-only excerpt as a prospective holdout. Check unusual scan order, multi-parcel duplication, label/source coverage, estimated versus promised semantics, and time-to-observation by carrier, geography and date.

## Evaluation and activation

- Separate fit, calibration and final holdout by acceptance timestamp. Fit uses delivery outcomes available by calibration start. Calibration uses outcomes available by holdout start. Holdout has a separate end of enrollment and later observation cutoff. Choose cohorts with adequate follow-up and assess whether late scans, missing promises, cancellations or unresolved deliveries bias inclusion. Use a fresh future holdout for any revisions made after inspecting the first holdout.
- Duration predicts elapsed days from carrier acceptance to observed delivery. Compare regularized Ridge with the training median using MAE and RMSE. A split-conformal 90% interval uses held-back calibration residuals and reports achieved coverage on the final holdout. The nominal level depends on stable residuals and carries no guarantee under temporal shift.
- Delay predicts delivery **after** the original deadline among shipments with confirmed delivery and eligible original deadlines. Compare regularized logistic regression with the fit-period late prevalence. A separate chronological set fits a sigmoid calibration model. Report Brier score, average precision and reliability bins with enough observations, overall and by carrier, service, origin/destination region and acceptance month. Include the raw classifier Brier score as a calibration reference. Unresolved and undelivered parcels are tracked separately. These models provide no prediction about failure to ever deliver.
- Minimum gates are 100 eligible rows per period and 20 of each outcome class per period for delay. These gates prevent especially unstable estimates and alone confer no validation. Inspect subgroup support and degradation, comparison with baseline, interval coverage, and calibration before considering release. Release requires partner permission, independent review and a reviewed artifact. No model has been fitted or evaluated on real U.S. parcel data.
- Saving a candidate writes a versioned local `.skops` artifact, a manifest with model/input checksums and cutoffs, and an aggregate evaluation report. The initial manifest is disabled for inference. An owner must review coverage and approve the manifest explicitly, and supply its SHA-256 over a separate trusted channel. Use the compatible sklearn environment and never trust raw or unreviewed artifacts. The offline inference gate only supports reviewed historical dates, carrier/service and region combinations observed sufficiently both during fit and holdout, and supported feature ranges and missingness. For live use, new temporal validation and a separate deployment decision are required.

### Offline integration test

Run `python -m pytest -q tests/test_us_prediction_integration.py` to exercise both
estimators through the training CLI, chronological calibration and holdout
evaluation, manifest review, and inference, with and without a weather archive.
Pytest generates the synthetic shipment and weather inputs and saves the resulting
artifacts in its temporary workspace. These runs check software behavior only.
The synthetic results and artifacts are excluded from Streamlit and deployment.

## Optional NOAA features

Supply a local normalized CSV via `--weather`. Each row carries `source,region,issued_at,available_at,valid_at,temperature_c,precipitation_mm,wind_mps`. For `NOAA_GHCN`, `valid_at` represents the end of the observation period and both issuance and documented availability must precede or equal acceptance. A daily summary cannot be used during its observation day. Use recent observations up to three days old. For `NOAA_HRRR`, preserve model run, release, and valid times. The join takes the latest available forecast for the hour six hours after the floored UTC acceptance hour. It joins both endpoints separately and preserves missing measurements. The cache is local and keyed by file content, and both training and reviewed inference bind to the archive digest.

Before adding weather in a real study, archive the public source version, document a stable sampling or aggregation method, and use verifiable release times. Drop rows with no defensible as-of timestamps from the archive. Missing archive data stays missing. Realized weather after acceptance can support retrospective error analysis only. Compare weather and weather-free variants on identical shipments in earlier validation, then evaluate the chosen design on an untouched holdout. State-level weather loses local and en-route conditions. Verify each domain and date range, especially areas outside the contiguous United States. The normalized archive interface does not retrieve or parse NOAA raw station or GRIB files.

Only UTC weekday and month are included today. Future distance features can use a versioned geography crosswalk available at acceptance, and federal holiday features can use a calendar known then. ZIP service areas and ZCTAs differ, and a federal holiday calendar does not establish carrier operations. No future tracking events, re-estimates, after-the-fact disruptions or delivery timestamps enter features. [NOAA observations](https://www.ncei.noaa.gov/access/search/datasets/daily-summaries/) · [NOAA HRRR archive](https://registry.opendata.aws/noaa-hrrr-pds/) · [Census ZCTAs](https://www.census.gov/programs-surveys/geography/guidance/geo-areas/zctas.html) · [Federal holidays](https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/)
