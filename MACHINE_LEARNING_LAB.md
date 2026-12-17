# Machine Learning Lab

Open **Machine Learning Lab** in the sidebar. Use **Explore the Curriculum**
to browse all 16 chapters, or select any chapter or study in **Lab section**.
Choose **Previous chapter** or **Next chapter** to move between adjacent topics.
Each chapter presents a key takeaway after the activity and links to related
research. Open **Technical Deep Dive** for methods, formulas and source links.

You can use the examples, research and practice projects offline without
a shipment, demo account or API key. Repository links require repository
access. **Compare prediction models** uses an analyzed shipment for a
read-only comparison. Without one, you can still inspect evaluation results
or select **Open Shipment Planner**. See the [migration inventory](#migration-inventory)
for the location of each tool.

## How RouteWise AI Predicts

Choose **How RouteWise AI Predicts** on the Lab overview or in **Lab section**.
**Follow a RouteWise Prediction** traces an editable example from ZIP areas,
parcel dimensions and the proxy calendar through the fitted models to the
decision rules. Under **Models**, inspect the signed terms of the Ridge
equation after encoding and scaling. These terms add to the raw output with
the intercept. They describe the fitted equation and cannot establish causation.
The separate calibrated logistic model estimates a simulated service miss
among delivered parcels. **Deliver by** is assessed against the rounded
calendar window. The dashboard compares clear-weather Ridge results across
services. The exploratory forest, weather overlay and OpenAI explanations
cannot select the carrier. Lab edits stay local and separate from Ask RouteWise
and the saved decision.

### Try the case study

1. Open the example editor to change the parcel, date, service, weather or priority.
   The default uses the next Monday on or after today. A saved shipment can
   be copied. Only matching saved quotes are considered. Changing package,
   mode, lane or ship date drops those references from the experiment.
2. Open the ten walkthrough stages. **System map** has expandable nodes.
   **Data & training** replays 100 seeded 2022 examples from the public-profile
   simulator without fitting a model. The four cohort counts use the public
   report and the separately linked forest manifest. The 120,000-row export
   and research studies remain independent.
3. Under **Models**, compare the two duration estimators on identical inputs.
   Inspect the classifier's sigmoid before and after calibration. Select
   **Stress** to see what happens to probability reliability. **Metrics guide**
   separates worked arithmetic from reported outcomes. Interval width is
   computed for this parcel. No cohort mean width is published.
4. In **What if?**, change only the deadline. Duration and risk stay fixed
   while deadline fit may change. Switch to a disruption to change inference.
   **Decisions** explains how the three priorities handle incomplete prices.
   These experiments use synthetic outcomes and cannot validate real accuracy.
5. Open **Ask RouteWise about this example** to explore local prompts at no cost.
   The link opens the existing assistant with its own saved shipment context.
   No Lab values are transferred. Conversation and search still require owner
   authorization as described in [API setup](API_SETUP.md).

[Project methods](PREDICTION_WORKFLOW.md) · [Deadlines](DELIVERY_DEADLINES.md)
· [Public sources](PUBLIC_SHIPPING_DATA.md) · [Reviewed duration and risk results](models/us_simulation_public/results.json)
· [Forest manifest](models/us_simulation_public_forest/results.json)

## Ask about an experiment

Open **Ask RouteWise** and try “Explain chapter 6 to a beginner,” “Why did Ridge
beat the forest?” or “What happens to interval coverage under stress?” Use the
chapter number to find the corresponding lesson. Open **Explore the evidence**
for related passages and links. For predictions, choose the shipment, service,
scenario and comparison model first. The app computes the numbers. The
assistant can explain the difference between simulated service risk and
your requested date. It cannot infer a causal effect from a feature value.

The active public-profile simulation, expanded 120,000-row academic evaluation,
practice models, historical mail data and Amazon routing results answer different
questions. None establishes real parcel accuracy. Request a technical explanation
or an analogy as a follow-up. [Optional online discussion and research](API_SETUP.md)
require owner approval. The chapters and their experiments work independently.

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
for staffing. Supplementary methods illustrate general practice. The lab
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
- [Summit Goods](DEMO_GUIDE.md) is fictional. No saved history enters practice training.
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
a conclusion. The duration and risk models use simulated outcomes.
Historical route sequences and published postal aggregates are separate studies.

## Migration inventory

The Delivery Dashboard contains **Shipping decision** and **Carrier quotes**.
For a current shipment, expand **How RouteWise Calculates This** and choose
**Explore the Machine Learning Lab**. Select **Return to Delivery Dashboard**
to resume the decision. Use the lab menu to open the same tools independently.

| Former dashboard content | Machine Learning Lab destination |
| --- | --- |
| Prediction Workflow comparison | **Compare prediction models** shows each verified duration, interval, arrival window, the difference in days and separate service risk. The dashboard uses Ridge. The exploratory forest and classroom fits cannot change a decision. |
| Workflow evaluation and glossary | **Research dashboard → Model selection** shares the duration scorecards with the comparison. **9. Choose a metric** contains definitions, formulas and calculators. |
| Eight workflow lessons | Problem definition → 1, data → 2, preparation → 3 and 5, model choice → 7 and 8, tuning → 11, evaluation → 6, 9 and 13, interpretation → 10 and 14, monitoring → 15. **Technical methodology and sources** groups project assumptions and reproduction links. |
| Dashboard scenario detail and proxy dates | **Compare prediction models → Scenario details and service calendars**. The dashboard retains the weather chart, uncertainty and deadline disclosures. |
| Dashboard evaluation details | **Research dashboard** includes the active holdout, baselines, calibration, recorded thresholds, importance, stress results, separate expanded evaluation, experimental refit and tariff audit. |
| U.S. Last-Mile Routing | **U.S. Last-Mile Routing Research** compares five precomputed Amazon examples, three sequences and both agreement metrics. |
| U.S. Delivery Simulation Lab | **U.S. Delivery Simulation Lab** uses the earlier synthetic bundle and its own normal and stress evaluations. |
| Historical Industry Research | **Historical Industry Research** provides the selected USPS product’s FY2019–2020 results and targets. |
