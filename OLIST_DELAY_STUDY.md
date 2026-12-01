# Delay classifier follow-up

The published July–August 2018 test from PR #9 has already been seen. This study does not score or tune on that period. The remaining September–October tail has only 20 orders before eligibility and outcome-maturity filtering. It cannot support a credible fresh final evaluation at the observed low delay prevalence. Keep delay probabilities out of the app. Require a new eligible forward cohort with enough late events before claiming improved accuracy.

## Reproduce the earlier-period analysis

From the repository root with ML dependencies installed, run:

```bash
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 python -m src.ml.delay_study --olist-zip data/olist.zip
```

Use the original Olist snapshot documented in [the dataset feasibility review](ML_FEASIBILITY.md). Fit the classifier on pre-February 2018 purchases with labels recorded before February 1. Fit a sigmoid to frozen model scores on February purchases whose outcomes were observed before April 1. Score the April–May validation purchases delivered before July 1. This analysis uses only outcomes from delivered orders, so it does not measure the chance of cancellation or non-delivery.

The additional candidate inputs were first item category, distinct basket categories, and maximum catalog item volume. These use order items and product metadata and assume the catalog snapshot reflects purchase-time details. Item volume is not measured parcel volume. Future candidates include same-state route indicators and geographic distance from an order-time origin/destination mapping. Gate promised lead time on proof it was available at placement. Never feed handoff, delivery, review, or final status fields into the model.

## Earlier validation results

| Classifier | Average precision | Brier score ↓ | Mean predicted risk |
| --- | ---: | ---: | ---: |
| Constant training prior | 0.0539 | 0.05097 | 5.00% |
| Existing features, logistic | 0.0902 | 0.05101 | 2.78% |
| Extra basket features, logistic | 0.0886 | 0.05105 | 2.77% |
| Extra basket features, class-weighted | 0.0878 | 0.13916 | 33.16% |
| Extra basket features, sigmoid calibration | 0.0886 | 0.05968 | 13.75% |
| Weighted basket model, sigmoid calibration | 0.0878 | 0.05821 | 13.08% |

Training, February calibration and April–May validation had 47,771, 6,231 and 13,519 orders, with 5.00%, 9.79% and 5.39% observed late rates. The shifts reflect period and cohort selection. Those percentages do not isolate a cause. Class weights substantially inflated probability estimates. Sigmoid calibration improved the weighted model's Brier score on this validation block but remained worse than the prior. Calibration of the unweighted basket model also worsened Brier. Ranking lift is insufficient evidence to release probabilities.

| Exclusive delivery-observation cutoff for the same April–May purchase window | Eligible deliveries | Late rate |
| --- | ---: | ---: |
| June 15 | 13,282 | 4.90% |
| July 1 | 13,519 | 5.39% |
| August 1 | 13,544 | 5.51% |

Tighter cutoffs selectively omit orders still in progress. For a future freeze, preregister the target, features, thresholds, fit and calibration windows, and a delivery-maturation period. Report reliability curves, uncertainty, class prevalence, and error by route and month. Compare to a constant prior on a genuinely unseen, sufficiently populated cohort before exposing delay predictions.
