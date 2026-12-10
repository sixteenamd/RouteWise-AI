# How RouteWise predicts delivery time and service-deadline risk

Open **Delivery Dashboard → Model Lab & Methodology → Prediction Workflow**.
From a shipment dashboard you can also open **How RouteWise Calculates This**
and select **Explore prediction workflow**. Select Ridge to see the result for
the service and weather scenario you last explored in Shipping decision.
Select Random forest to review its evaluation. Ask RouteWise can explain the
current result, the inputs, the interval, and the choice of Ridge.

## What goes into a prediction

RouteWise maps the entered ZIP areas to covered states. Both models use carrier,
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
| 2024 | Compare Ridge and random forest by MAE using outcomes observed before 2025 | Not reported separately |
| 2025 | Evaluate the chosen models on a separate chronological holdout | 3,851 |

Ridge had the lower 2024 selection MAE. The 2025 results summarize performance
after selection. The dashboard artifact stores only the chosen Ridge pipeline
and a separate logistic regression classifier with sigmoid calibration for
service-deadline miss risk. The existing training script evaluates random
forest and saves its scores but discards the alternate fitted estimator. This
view does not train, load, or switch to another estimator.

| Duration model | 2024 selection MAE, days | 2025 holdout MAE, days | 2025 holdout RMSE, days |
| --- | ---: | ---: | ---: |
| Ridge regression | 0.889 | 0.921 | 1.276 |
| Random forest | 0.938 | 0.959 | 1.316 |
| Training-median baseline | — | 1.688 | 2.054 |

MAE is average absolute error. RMSE gives larger errors more weight. Both are
measured in days, and lower is better. Scores in the app come from the pinned
manifest. The manifest and reference data hashes are checked even when the
estimator is unavailable. For dashboard inference, the existing loader also
checks the model file hash and restricts Skops types. A missing or mismatched
artifact cannot produce a new current-shipment prediction. [Reviewed synthetic results](models/us_simulation_public/results.json)

## How to read a shipment result

- **Delivery time** is elapsed calendar days from simulated carrier acceptance
  to simulated delivery. The app clamps negative estimates to zero.
- **Nominal 90% interval** adds and subtracts a fixed margin derived from
  absolute errors in the 2023 calibration cohort. The lower bound is floored
  at zero. The interval contained 89.6% of synthetic outcomes in the 2025
  holdout and 46.0% under the shifted stress generator. It is not a probability
  statement about an individual real shipment.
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
outcomes. Real-world accuracy and calibration remain unverified.

## Reproduction and assistant privacy

Reproduce the public-profile experiment in a separate directory with
`python -m src.us_simulation.train /tmp/routewise-public-review --public-profile`.
The script reads the pinned public reference and writes a report and the winning
bundle. Generated files are separate from the reviewed app artifact. See the
source audit for the reference provenance and review process.
[Public shipping data and reproduction](PUBLIC_SHIPPING_DATA.md)

Ask RouteWise builds explanations locally from the current saved shipment,
selected service and weather scenario, and reviewed metrics. With OpenAI
enabled and opted in, the model can select an additional approved paragraph
from a small allowlist. The app supplies the paragraph itself, so model output
cannot add facts or claim effects for individual features. The explanation
still works locally when AI is disabled or fails. [OpenAI configuration and data sent](API_SETUP.md)
