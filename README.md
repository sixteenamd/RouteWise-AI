# RouteWise AI

RouteWise AI is an interactive Streamlit application developed for BSAN 750.
It helps users compare domestic U.S. parcel shipping options from USPS, UPS
and FedEx, explore modeled delivery times and delay risk, and analyze recorded
shipping expenses and outcomes. The Machine Learning Lab explains the data,
models and evaluation workflow used in the project through interactive examples.

## Get started

[Open the deployed RouteWise AI application](https://routewise-ai.streamlit.app/).

Use the account invited to the private Streamlit app. The core shipment
planner, dashboard, demo history and learning lab work without an OpenAI API
key. If Streamlit shows a sleeping-app screen, select **Yes, get this app back
up!** and allow the app to load.

### Try the app in five minutes

1. **Shipment Planner** — Use the example below or enter your own domestic parcel.
   Set Shipping date to today, leave Deliver by blank for this first test and
   select **Analyze My Shipment**.

   | Example input | Value |
   | --- | --- |
   | Origin ZIP | 90210 (Beverly Hills, CA) |
   | Destination ZIP | 80202 (Denver, CO) |
   | Weight | 8 lb |
   | Dimensions | 14 × 10 × 8 in |
   | Shipping priority | Balanced |

2. **Delivery Dashboard** — Review the recommended service, estimated delivery
   window, synthetic delay risk and price source. Expand **Compare All Services**
   to inspect the six options. Change the priority or modeled weather scenario
   to see how the comparison changes. Modeled arrival dates and forecasts can vary at the time of testing.
3. **My Shipments** — Expand **Demo Mode** and select **Load Demo History**.
   On Overview, leave the filters unchanged. You should see 248 fictional
   shipments, 246 recorded payments, total spend of $12,869.87 and an average
   paid shipment of $52.32. No file import is necessary.
4. **Ask RouteWise** — With Demo Mode still active, ask "How much did I spend
   last month?" (the demo's fictional November 2026 total is $1,547.33 across
   40 shipments). If OpenAI is unavailable, use **Assistant settings & diagnostics
   → Offline mode**. Then return to My Shipments and choose **Exit Demo Mode**
   to restore your ordinary session.
5. **Machine Learning Lab** — Select **How RouteWise AI Predicts** in the lab
   section selector. Walk through a prediction, compare Ridge and Random
   Forest, inspect the metrics, and change an input in the What if? view.
   **Explore the Curriculum** opens the full 16-chapter learning section.

The same example can be repeated in another browser using an authorized
viewer account. Predictions are based on synthetic educational scenarios.
No purchase, booking, or carrier API is required to complete this walkthrough.

## Sample data for testing and review

- [Summit Goods demo history (JSON)](references/summit_goods_demo.json) contains
  the fictional shipment and tracking records loaded by Demo Mode. The
  submission also includes a spreadsheet-friendly CSV of 248 shipments.
- [Sample model training records (CSV)](submission/training_sample_100.csv)
  contains 100 evenly spaced records from the 3,853 eligible 2022 fitting
  observations. Open it in a spreadsheet or Python to inspect the raw model
  inputs and two targets. The full 3,853-row training CSV and complete 16,000-row
  training and evaluation archive are supplied separately with the course
  submission.
- The [academic dataset guide](ACADEMIC_SUBMISSION.md) describes the separate
  120,000-row generated academic dataset and how to reproduce its archive.

The app loads its bundled models and demo history automatically. The training
CSV is for reviewing the machine learning workflow and does not need to be
uploaded into Shipment Planner. The model data was regenerated from the
published seed 4219 and pinned public reference; eligible cohort counts and
the reported MAE, RMSE, Brier score and average precision were reproduced.
The original generator kept the full records in memory. These are verified
regenerated synthetic observations, with observed carrier validation reserved
for future work.

### How the predictive models were developed

The active dashboard uses Ridge regression to estimate elapsed delivery days
and calibrated logistic regression to estimate the chance of missing the
simulated service deadline among delivered parcels. Price estimates and
shipping preferences are handled by a separate decision rule.

A 16,000-record public-profile simulator generated shipment features and
synthetic delivery outcomes. Intake checks schema, timestamps and measurements.
Preprocessing encodes categories, imputes missing numeric fields using training
medians, and scales numeric fields. The chronological cohorts were kept separate:

| Cohort | Eligible delivered records | Purpose |
| --- | ---: | --- |
| 2022 | 3,853 | Fit models |
| 2023 | 3,845 | Calibrate delivery intervals and delay probabilities |
| 2024 | 3,853 | Compare duration models |
| 2025 | 3,851 | Evaluate the selected models |

The remaining 598 undelivered or censored scenarios were excluded from the
supervised cohorts. Ridge had lower selection MAE than Random Forest (0.889 vs.
0.938 days). On the final holdout, Ridge achieved 0.921 days MAE and 1.276 days
RMSE. MAE is the average absolute delivery-time error. RMSE gives large
errors greater weight. The calibrated logistic model achieved a Brier score of
0.148 (mean squared probability error) and average precision of 0.644 (ranking
performance across recall levels). Lower MAE, RMSE and Brier scores are better. Higher average precision is better. The nominal 90% Ridge interval covered 89.6% of the
synthetic holdout and 46.0% of the shifted stress-test outcomes. These results
describe simulated data and do not establish real-world carrier performance.

The training sample's duration_days and service_deadline_missed columns are
the two targets. shipment_id is a generated record ID and is excluded from
inference. The delay model also uses promise_hours; the duration model excludes
it. The six weather indicator columns, weather_0 through weather_5, represent
Clear, Snowstorm, Heavy rain, Extreme temperatures, Strong winds and Severe
regional disruption, respectively. See [Prediction workflow](PREDICTION_WORKFLOW.md)
for full feature, model, metric and reproduction details.

## Using the app

The following sections provide additional guidance for everyday use.

### Ask RouteWise

**Ask RouteWise** explains real app calculations using your current shipment,
authorized history and reviewed research. You can start directly in chat.

1. Ask “What happens if I need delivery two days earlier?” If details are
   missing, reply with the requested fields. For example, enter
   `90210 to 80202, 8 lb, 14 x 10 x 8 in, ship YYYY-MM-DD, original deadline YYYY-MM-DD, Balanced`.
   Use actual upcoming dates. Give ZIP codes only. Never share a street address.
2. Ask “Would FedEx be better?” or “What if money were no concern?” Compare
   original and revised dates, modeled arrival windows and price sources.
   Ask about severe weather to explore a synthetic disruption. Say **reset
   scenario** to return to the saved shipment. No edits to history, the
   dashboard or saved quotes are made.
3. Ask “Explain prediction intervals using a simple example” or “Why did
   Ridge beat the forest?” Read the reviewed synthetic results alongside
   the explanation. Choose **Explore the evidence** for the related lessons.
4. For a business review, ask “What is my average shipping cost?”, then
   “What about UPS?” and “How does that compare to FedEx?” Use **Calculation
   details & CSV** to inspect the period, missing evidence and grouped totals.
   Ask for a monthly chart or test a hypothetical percentage reduction.
   Spending includes recorded zero payments and excludes quotes and blanks.
   To practice, choose **My Shipments → Demo Mode → Load Demo History**.
   Exit Demo Mode to return to your personal history. Changing profiles
   resets the conversation.

[Analytics guide, examples and limitations](CONVERSATIONAL_ANALYTICS.md)

Local guidance works without a key. When the owner authorizes automatic
conversation, typing a question and submitting it or selecting a suggestion
can send two requests to OpenAI with a filtered question, recent discussion,
filters and relevant facts or aggregates.
Use **Assistant settings & diagnostics → Offline mode** to keep the exchange
local. Keep private details out of chat. **Clear conversation** resets memory.

Optional public research uses a separate approved topic without your shipment
or chat history. Follow its inline links to check the source. A configured
key alone does not enable expanded sharing or search.
[Owner setup, privacy and costs](API_SETUP.md) · [How answers are grounded](OPENAI_EXPLANATIONS_PLAN.md) · [Example conversations](ASSISTANT_REVIEW.md)

### Explore the Machine Learning Lab

Open **Machine Learning Lab** from the sidebar. Choose
[How RouteWise AI Predicts](MACHINE_LEARNING_LAB.md#how-routewise-ai-predicts)
to trace an editable example from shipment inputs to the recommendation.
Inspect fitted Ridge terms, compare the forest, explore calibrated service
risk and change one input at a time. The case study uses reviewed synthetic
models and runs locally without credentials or an existing shipment. It
leaves the planner, dashboard and saved decisions unchanged.

Choose **Explore the Curriculum**
to browse 16 independent chapters, or jump straight to any topic in **Lab section**.
Each chapter includes Guided Learning, a Technical Deep Dive, an experiment,
a key takeaway and links to related research. You can start anywhere.

Use **Research dashboard** to inspect model evaluations and the pricing audit.
Separate studies cover historical last-mile routes, an earlier delivery simulator
and USPS mail-product performance. **Technical methodology and sources** explains
the project’s assumptions, training procedure and evaluation.

Try changing a late-alert threshold in chapter 8, then compare ordinary and
severe conditions in chapter 13. In chapter 16, build a practice model and
download your final report. Exercises use generated data and run locally in the
Streamlit process. You can use the lab without an API key or shipment history.
[Lab guide, migration inventory and reproduction instructions](MACHINE_LEARNING_LAB.md)

### Plan and compare a shipment

The **Delivery Dashboard** has two sections. **Shipping decision** compares
services, and **Carrier quotes** lets you add prices and terms you obtained.

1. Open **Shipment Planner**. Enter the origin and destination ZIP codes, package
   weight in pounds, dimensions in inches, and shipping date. Choose
   **Cheapest**, **Fastest**, or **Balanced**. Add a **Deliver by** date if you
   have a deadline, then select **Analyze My Shipment**.
2. In **Delivery Dashboard**, read the outlook just below **Deliver by**. Change
   the preference or deadline there to update the comparison. Use **Compare
   carriers** to explore individual services, **Compare All Services** for the
   full table, and **Pricing sources & methodology** for rate dates and fees.
3. To add a quote, choose **Carrier quotes → Add an Actual Carrier Quote**.
   Enter or paste the total and service terms you received, confirm the
   applicable fees and eligibility, then choose **Save quote**. Return to
   **Shipping decision** to review the comparison. Changing only the preference
   or delivery deadline keeps your quotes. Editing the underlying shipment
   clears them.
4. Select **Save shipment decision** to add it to **My Shipments**. Use
   **Overview** to review recorded spending and delivery outcomes. Under
   **Tracking**, you can record events and open the official carrier site for
   verified scans. History is session-based by default. Use **Import, export &
   account history** to export a copy.
5. Open **Ask RouteWise** for an explanation of the current comparison or a
   question about your saved history. The offline assistant is available by
   default. [Optional OpenAI setup](API_SETUP.md)

To inspect a prediction, choose a service and weather scenario in **Shipping
decision**. Expand **How RouteWise Calculates This** and choose **Explore the
Machine Learning Lab**. Compare Ridge and Random forest for that same
shipment, then select **Return to Delivery Dashboard**. Exploring the forest
does not change Ridge-based recommendations, quotes or saved decisions.

For a demo, use the planner’s prefilled Beverly Hills (90210) to Denver (80202)
parcel. To explore fictional shipment history, go to **My Shipments → Demo Mode
→ Load Demo History**. **Exit Demo Mode** restores your ordinary session.
[Presentation walkthrough](DEMO_GUIDE.md)

## Understand the results

- Published retail prices and historical ranges are educational estimates.
  Confirm the total and terms with the carrier before shipping. A lower price
  within one source, such as USPS retail postage, does not establish the lowest
  cross-carrier total.
- Arrival windows and delay probabilities come from a synthetic-data model.
  Use them to explore scenarios. Confirm delivery commitments with the carrier.
  Current NWS forecasts and NOAA radar are displayed separately from the modeled
  weather scenarios.
- The carrier map uses public facility records and geographic estimates.
  Facility connections are illustrative, and any air legs are hypothetical.
  Use official carrier tracking to verify actual shipment events.
  [Carrier map sources and methodology](CARRIER_ROUTE_MAP.md)

## Run locally and develop

For a local copy, use Python 3.12.
Python 3.10 is also tested. From your repository checkout:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows PowerShell, use `.\.venv\Scripts\Activate.ps1` to activate the
environment. Open the local URL printed by Streamlit. The planner, dashboard,
and offline assistant work without API keys.

### Run the tests

With the virtual environment active, install the test dependencies and run pytest:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

GitHub Actions runs the suite on Python 3.10 and 3.12. The Streamlit entry point
is `app.py`, pages live in `app_pages/`, and shared logic lives in `src/`.
[Team workflow and private deployment](TEAM_WORKFLOW.md)

## Project references

- [Modeling workflow and reviewed model comparison](PREDICTION_WORKFLOW.md)
- [Public shipping data and synthetic evaluation](PUBLIC_SHIPPING_DATA.md)
- [Delivery deadline methodology](DELIVERY_DEADLINES.md)
- [Academic dataset and reproduction](ACADEMIC_SUBMISSION.md)
- [U.S. last-mile routing research](US_ROUTING_RESULTS.md)
- [Operational prediction validation requirements](US_PREDICTION.md)
- [U.S. delivery simulation research](US_SIMULATION.md)
- [Kaggle data feasibility review](US_KAGGLE_DATASETS.md)
