# How RouteWise predicts delivery time and service-deadline risk

For an editable case study, open [How RouteWise AI Predicts](MACHINE_LEARNING_LAB.md#how-routewise-ai-predicts)
in the Machine Learning Lab. It exposes actual fitted Ridge terms and
transformed values with a numerical check against dashboard inference.
These terms depend on the coding and do not establish causal effects.

For your dashboard result, open **Machine Learning Lab → Compare prediction models**. For a direct
comparison from **Delivery Dashboard → Shipping decision**, select a
service and weather scenario, expand **How RouteWise Calculates This** and
choose **Explore the Machine Learning Lab**. Ridge is the default. Choose
**Random forest** to highlight its exploratory estimate. Both models use the
same shipment inputs. Compare their durations, calibrated intervals, arrival
windows and the forest-minus-Ridge difference. Select **Return to Delivery
Dashboard** to resume the shipping decision.

Without an analyzed shipment, inspect the synthetic evaluations or open
**Shipment Planner**. Use **Explore the Curriculum** for experiments,
chapter 9 for metric definitions, **Research dashboard** for evaluation
details and **Technical methodology and sources** for the project methods.
See the [lab guide](MACHINE_LEARNING_LAB.md#migration-inventory).

Shipping decisions, rankings and recommendations continue to use Ridge. If the
forest artifact is unavailable, the panel explains the failure and shows the
Ridge result. The comparison cannot establish how much a particular input
affected the result. Ask RouteWise can explain the selected model, compare
both outputs for the current inputs, and define the evaluation metrics.

## What goes into a prediction

RouteWise maps the entered ZIP areas to covered states. The duration and risk models use carrier,
service, endpoint states, a state reference distance, weight in ounces and
dimensions in inches, month and weekday of simulated acceptance, holiday
pressure, the planned calendar time, and indicators for the selected synthetic
weather scenario. The delay model also receives the hours between simulated
acceptance and the simulated service deadline.

Public USPS and FedEx product descriptions inform nominal service windows. A
public federal holiday calendar informs a calendar proxy, and NOAA Storm Events
state/month summaries from 2022–2023 inform the generator’s weather mix. The
storm summaries were compiled retrospectively. They are seasonal inputs to the
generator, not weather that was observed for individual shipments. UPS timing,
carrier service days, simulated acceptance, handling and disruption amounts,
and all parcel outcomes are simulator assumptions. Distance is based on state
reference points, with 60 miles for same-state moves. The dashboard maps the
entered shipping date to a supported 2025 proxy date for each service and
projects the elapsed-time interval onto the entered shipment calendar.

Your entered quotes, comparison preference, requested date, live forecasts,
and displayed carrier route are handled separately from inference. RouteWise
does not calculate individual feature attribution. A description of inputs
does not establish which input changed one particular prediction.
[Public sources and assumptions](PUBLIC_SHIPPING_DATA.md)

## How the models were fitted and evaluated

The public-profile simulator generated 16,000 shipments across four periods,
with 4,000 per year. Intake validates the schema, identifiers, geography,
numeric measurements and timestamps. Training and scoring use synthetic
delivered parcels observed by their applicable cutoffs. Unresolved and
undelivered parcels are excluded. Model preprocessing encodes categories
as indicator columns and fills missing numeric inputs with training medians
before scaling them. Preprocessing is fitted only on the training cohort.

| Simulated acceptance cohort | Purpose | Eligible delivered rows reported |
| --- | --- | ---: |
| 2022 | Fit the duration and delay models | 3,853 |
| 2023 | Set duration interval width and calibrate the delay scores | 3,845 |
| 2024 | Compare Ridge and random forest by MAE using outcomes observed before 2025 | 3,853 |
| 2025 | Evaluate the chosen models on a separate chronological holdout | 3,851 |

The project compared two fixed candidates by 2024 selection MAE. Ridge used
regularization strength 10 with the LSQR solver. Random forest used 40 trees,
maximum depth 6, at least 25 training samples per leaf, and seed 4219. A general
modeling project might test multiple settings per candidate on validation data.
This project compared the two configurations without a hyperparameter search.
Ridge had the lower selection MAE. The 2025 results summarize performance
after selection. The dashboard artifact stores only the chosen Ridge pipeline
and a separate logistic regression classifier with sigmoid calibration for
service-deadline miss risk. The separate exploratory artifact retains the
reproduced random forest duration pipeline and its calibration margin. The
forest estimates delivery time by averaging 40 decision trees. Logistic
regression supplies the risk figure shown alongside either duration model.

| Duration model | 2024 selection MAE, days | 2025 holdout MAE, days | 2025 holdout RMSE, days |
| --- | ---: | ---: | ---: |
| Ridge regression | 0.889 | 0.921 | 1.276 |
| Random forest | 0.938 | 0.959 | 1.316 |
| Training-median baseline | — | 1.688 | 2.054 |

MAE is average absolute error. RMSE gives larger errors more weight. Both are
measured in days, and lower is better. Scores in the comparison come from the
pinned public-profile evaluation. The reproduced forest selection MAE and
holdout MAE/RMSE match those scores exactly. For current forest inference the
loader verifies the explorer manifest, the pinned public-profile parent and
reference, and the estimator file hash before loading. Skops uses the existing
`numpy.dtype` trust allowlist and the loader checks for a fitted random forest
pipeline. [Dashboard evaluation](models/us_simulation_public/results.json) ·
[Forest manifest](models/us_simulation_public_forest/results.json)

## How to read a shipment result

- **Delivery time** is elapsed calendar days from simulated carrier acceptance
  to simulated delivery. The app clamps negative estimates to zero.
- **Nominal 90% interval** adds and subtracts the selected estimator’s margin
  derived from its absolute errors in the 2023 calibration cohort. The lower
  bound is floored at zero. Ridge uses **2.041 days** and random forest uses
  **1.983 days**. Coverage was **89.6%** for Ridge and **89.0%** for forest in
  the 2025 synthetic holdout. Under the shifted stress generator it fell to
  **46.0%** and **44.2%**, respectively. These are aggregate synthetic results.
- **Service-deadline miss risk** is a calibrated probability of delivery
  exceeding the simulated service deadline, conditional on a parcel being
  delivered. The logistic calibrator is fitted to raw classifier scores in the
  2023 cohort. The 2025 holdout Brier score was 0.148 versus 0.197 for a constant
  training-late-rate baseline. Brier is mean squared probability error.
  Holdout average precision was 0.644. It describes how well the scores rank
  late cases and depends on how common those cases are. Under the synthetic
  stress test, Brier rose to 0.493, worse than its 0.476 baseline.
- **Deliver by** is your requested date at the destination. RouteWise compares
  the calendar arrival window with that date and labels the fit as likely,
  uncertain, unlikely, or insufficient evidence. It does not use the
  service-deadline risk as a probability of missing the requested date.
  [Deadline methodology](DELIVERY_DEADLINES.md)

The stress set raises weather penalties, handling time, and disruption rates
inside the simulator. The results illustrate sensitivity to those changes.
The model has not been trained or validated on actual carrier delivery
outcomes. Before operational use, obtain permissioned shipment records and
independently validate duration errors and interval coverage on later real
shipments. Track changes in route and service mix, review errors after outcomes
arrive, and revalidate or recalibrate when coverage or errors drift.

## Reproduction and assistant privacy

Run the public-profile forest reproduction with a new or empty directory:

```sh
python -m src.us_simulation.train /tmp/routewise-forest-review --random-forest-artifact
```

Use the pinned public-profile parent and the Python dependencies listed in the
forest manifest. The build used Python 3.12.14. The script takes the simulator
configuration and reference identity from the parent manifest, uses the
existing chronological intake and preprocessing, and evaluates the forest
against the published selection and holdout scores. It also records the
forest’s margin, stress results and score deltas. Two builds had identical
configuration, calibration and evaluation metrics. Skops serialization
generates archive identifiers, so the file hash can differ across reproductions.
Verify the emitted model and manifest hashes and the Skops types before
proposing a new digest. Keep the original dashboard bundle in place.
[Public shipping data and reproduction](PUBLIC_SHIPPING_DATA.md)

Ask RouteWise computes the selected model’s evidence locally. With owner-authorized
conversation, OpenAI can explain the filtered question using the selected service,
modeled weather, duration, interval, separate logistic risk and relevant excerpts.
Figures remain visible locally. No individual causal effect is inferred.
[Privacy, offline mode and configuration](API_SETUP.md)
