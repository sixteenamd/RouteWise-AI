# Machine Learning Lab

Open the fifth sidebar page in RouteWise AI. No shipment, demo account,
external API or credentials are required. Choose **Start learning** or use
**Curriculum** to jump directly to a lesson or the research dashboard.
Correct answers advance the session progress bar. The expandable technical
notes and linked source files support independent review. Repository links
require repository access. All teaching activities run offline.

## Teaching path

| Chapters | Question | Practical work |
| --- | --- | --- |
| 1–2 | What should a shop predict, and what evidence is available? | Trace a decision through the app. Filter a sample and inspect labels and source types. |
| 3–4 | Can we trust the rows? | Clean deliberate errors. Compare frequencies, quartiles, delay prevalence and correlation across slices. |
| 5–6 | What is known at prediction time? | Inspect fitted encoders and standardized values. Introduce future rows, target leakage and preprocessing leakage in practice. |
| 7–8 | How do we estimate time or flag a miss? | Compare regressors and residuals. Move an alert threshold and inspect the confusion matrix, curves and calibration. |
| 9–10 | How big is a mistake? | Calculate loss, change nominal interval coverage and test a customer deadline. |
| 11–12 | Why do apparent improvements fail? | Search small depth grids. Reproduce eight controlled interventions on a toy curve or binary trials. |
| 13–14 | Will the result transfer? | Inspect severe disruption, grouped importance and weather ablation. Change a parcel and compare paired outputs. |
| 15–16 | How should a model be used? | Trace governance steps. Train, validate, freeze and download a practice study for one or both objectives. |

For a short classroom demonstration, predict how raising the threshold in
chapter 8 will affect missed alerts before moving it. Then open chapter 13.
Compare average precision with the late share and inspect the severe reliability
plot. Ask which evidence a manager would need before using the probabilities
for staffing. Supplementary methods illustrate general practice. The course
uses the BSAN 750 project as a case study, with no assumption about syllabus
coverage.

## Sources and boundaries

- The [active report](models/us_simulation_public/results.json) covers 16,000
  synthetic scenarios with public-profile inputs, seed 4219. Eligible observed
  deliveries fit in 2022, calibrate in 2023, select duration in 2024 and test in
  2025. Ridge beat the [forest](models/us_simulation_public_forest/results.json)
  on selection MAE. The dashboard uses Ridge and a separate sigmoid-calibrated
  logistic regression for missing the simulated service deadline conditional
  on delivery. A customer deadline uses a [calendar window rule](DELIVERY_DEADLINES.md).
  [Methods and scores](PREDICTION_WORKFLOW.md) · [Training](src/us_simulation/train.py)
- Read-only examples use [dashboard validation and calendar handling](src/education/prediction.py)
  and [verified artifact loading](src/us_simulation/lab.py). The example date
  defaults to tomorrow. Match dates and inputs to reproduce a scenario. Public
  service descriptions and historical weather priors inform the generator.
  Carrier map geometry and live weather displays are independent. Scenario
  differences and grouped permutation results cannot identify individual causes.
  [Public inputs](PUBLIC_SHIPPING_DATA.md) · [Route map](CARRIER_ROUTE_MAP.md)
- The [academic sample](references/lab_sample.csv) selects 20 columns from
  every 150th row starting at one-based row 75 of the verified v2 export,
  200 rows per year. This systematic sample can reflect ordering effects.
  The [expanded manifest](references/lab_expanded.json) contains separate
  evaluation on the 120,000-scenario configuration and an independent stress
  run. The expanded holdout comparison uses planned time as its duration
  baseline. The [experimental refit](references/lab_refit.json) used the same
  larger configuration, the trainer’s four cohorts and more severe stress.
  Both files are archived reports. The refit supplies no inference artifact.
  [Dataset dictionary and refit protocol](HYBRID_SHIPPING_DATA.md)
- The [pricing audit](scripts/audit_precision.py) recalculates local reference
  checks on demand. The dated prices and later snapshots are excluded from
  prediction features. [Pricing evidence](PRECISION_PRICING.md)
- [Summit Goods](DEMO_GUIDE.md) is fictional. No user records enter the lab.
  Permissioned, timestamped labels including unresolved shipments, independent
  tests on later lanes and ongoing monitoring are necessary for operational
  claims. [Observed-data requirements](US_PREDICTION.md) · [Dataset review](US_KAGGLE_DATASETS.md)

## Reproduce the activities

Install the project development requirements from the repository root. Run
the following in a Python 3.10 or 3.12 environment.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q tests/test_ml_lab.py
python -m streamlit run app.py
```

To reproduce the sample locally with Python 3.12, build the academic parent
and extract the same columns. The script verifies the decompressed v2 digest
before writing the lab sample. The original export stays outside Git.

```bash
python -m scripts.build_hybrid_shipments --pricing-version 2 --output artifacts/lab-v2 --seed 182071 --rows-per-year 30000
python -m scripts.build_lab_sample artifacts/lab-v2/generated_shipments.csv.gz
```

The active comparator uses absolute calibration residuals ranked at
`ceil((n+1) × 0.90)`, with the lower endpoint floored at zero. Chapter 10
applies the same rank rule to a practice planned-time baseline with adjustable
coverage. Check the [finite-sample implementation](src/us_prediction/train.py).
Raw and calibrated Brier scores are nearly equal. Classification thresholds
in the research view are limited to recorded points.

The [practice generator](src/ml_lab/data.py) uses seed 750 and 240 scenarios
per year. Every 19th weight starting at index zero is hidden. Duration and
service-miss labels are available only for simulated deliveries. The practice
pipeline uses training-only median imputation or complete cases. Chronological
development uses 2022–23 for training and 2024 for validation. Random mode
reshuffles those three years, stratifying binary labels. Both reserve 2025.
The capstone evaluates the selected estimator without refitting, once per
objective per session. Refreshing into a new session resets this teaching
guard. It cannot make repeated classroom experimentation an independent
scientific study.

[Experiment code](src/ml_lab/experiments.py) limits one fit to 1,000 rows,
trees to depth 12 and ensembles to 50 trees. The grid tests at most five
depths. The last six comparisons per exercise and the latest fitted practice
models live in session memory. Data is cached and training requires an explicit
button. No estimator is written to disk. The separate failure demonstrations
use 520 seeded examples of a nonlinear relationship or a binary generator.
The sample cleaning exercise uses intentionally simplified IDs and validation
rules. [Actual intake contract](src/us_prediction/ingest.py)

## Interpretation

Use MAE and RMSE in days and inspect residuals, R² and bias. For alerts,
inspect precision, recall, specificity, F1 and accuracy at a chosen threshold.
ROC-AUC and average precision measure ranking. Brier score and reliability
address probability quality. Undefined ratios stay blank. The
[reference cards](app_pages/lab/metrics.py) also cover MSE, MAPE, log loss,
coverage, width and business measures. Classroom classifiers use raw scores.
Practice estimates have no independently calibrated deployment intervals.
Record the benchmark, score differences and decision costs before drawing
a conclusion. All shipment outcomes used in the lab are simulated.
