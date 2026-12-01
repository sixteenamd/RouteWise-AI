# Olist supervised learning results

## Cohort and prediction time

At order placement, the model uses purchase month and weekday, seller and destination state, item and seller counts, and item catalog weight and maximum item length. These fields are treated as order-time inputs, with snapshot catalog metadata assumed to represent the items at purchase. The seller state is grouped for multi-seller orders. Item measurements do not describe a packed parcel. Promised lead time was omitted from predictors because its order-time availability is unverified.

Both labels become observable when delivery is recorded. Delay is delivery after the promised calendar date. Duration is fractional elapsed days from purchase to delivery, including fulfillment. Final status, delivery and handoff timestamps, promise, and identifiers are excluded from predictors. Handoff is used only to reject impossible event sequences when present. The study excludes nondelivered, canceled, unresolved, and invalid orders. The probability is conditional on the observable delivered cohort, and it cannot quantify non-delivery risk. Outcome recording lag is not available, so delivery event time is used as a proxy for label availability.

## Run locally in Codex Cloud

Download the original [Olist ZIP](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) into the ignored `data/` directory. The profiled ZIP SHA-256 was `967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784`. Use the dataset for noncommercial coursework under CC BY-NC-SA 4.0. Keep data and generated model bundles local.

```bash
python -m pip install -r requirements-ml.txt
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 python -m src.ml.train \
  --olist-zip data/olist.zip --output artifacts/olist
```

The command writes metrics and a Joblib bundle. Load only trusted bundles produced by the training command, using matching dependencies. `src.ml.inference.predict` accepts loaded models and a DataFrame matching the purchase-time feature list. Neither training nor inference uses an API key.

## Chronological experiment

| Split | Purchase window | Label cutoff, exclusive | Orders |
| --- | --- | --- | ---: |
| Train | Before April 2018 | April 1, 2018 | 60,445 |
| Validation | April–May 2018 | July 1, 2018 | 13,519 |
| Holdout | July–August 2018 | October 18, 2018 | 12,507 |

June is a gap for validation labels to mature. The holdout uses the last observed October delivery as the basis for its observation cutoff. These cutoffs can exclude longer deliveries, particularly near a boundary. Compare maturity sensitivity and provide subgroup uncertainty before treating these results as representative. Preprocessing is fit on training orders only. Select by validation average precision or MAE, then compare the selected model and baseline on the untouched holdout.

| Task | Validation baseline | Validation candidate 1 | Validation candidate 2 |
| --- | --- | --- | --- |
| Delay, average precision | Prior 0.0539 | Logistic 0.0844 | Histogram gradient boosting 0.0744 |
| Duration, MAE days | Median 5.811 | Ridge 5.143 | Histogram gradient boosting 4.624 |

| Final holdout | Baseline | Selected model |
| --- | ---: | ---: |
| Delay average precision | 0.0481 | 0.0534 |
| Delay ROC-AUC | 0.5000 | 0.5466 |
| Delay Brier score, lower is better | 0.04588 | 0.04678 |
| Duration MAE, days | 4.942 | 3.626 |
| Duration median absolute error, days | 4.650 | 3.059 |
| Duration RMSE, days | 6.091 | 4.935 |

Holdout delay prevalence was 4.81%. Logistic regression improved ranking slightly but had worse probability error than the constant prior. Do not publish those probabilities as reliable. A future experiment should use a separate earlier calibration window and evaluate on a newly designated holdout. Duration MAE fell by 1.32 days (26.6%) in this comparison. These are historical Brazilian marketplace results. They provide no evidence of performance for U.S. carriers, current shipping conditions, or shipping prices. The app does not surface these experimental models yet. [Optional explanation feature plan](OPENAI_EXPLANATIONS_PLAN.md)

## Historical Streamlit demo

The app loads only the reviewed duration pipeline in `models/olist_duration`. This directory contains fitted parameters, encoder categories and an aggregate evaluation manifest. It contains no raw orders, addresses, customer IDs or training rows. GitHub review is the trust boundary for updates to the model and its manifest. Streamlit Community Cloud installs inference dependencies from `requirements.txt`. At runtime, the loader checks the artifact digest against the reviewed manifest, uses a fixed skops type allowlist, and has no upload or external download path. Use only the repository-reviewed artifact. The manifest checksum detects a mismatch with the reviewed release.

To regenerate the candidate release from the original ZIP after installing `requirements.txt`, run:

```bash
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 python -m src.ml.duration_artifact \
  --olist-zip data/olist.zip --output artifacts/olist-release
```

The exporter checks the reviewed source ZIP digest. Compare the resulting metrics and feature behavior before replacing the reviewed model and manifest in the same PR. Serialization identifiers can differ between equivalent builds. Give model changes a separate review. The demo does not train at startup or require an API key. Olist source attribution and noncommercial share-alike terms apply to use of this historical demonstration.
