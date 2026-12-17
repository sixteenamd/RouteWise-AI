# RouteWise AI

RouteWise AI is a Streamlit app for comparing domestic U.S. parcel shipping
options. Enter a shipment to see educational price estimates, modeled arrival
windows, and weather context for six USPS, UPS, and FedEx services. You can add
quotes you obtained from carriers, save a shipping decision, and review the
outcomes you record. RouteWise AI was developed for BSAN 750.

## Try the app

Open the [Streamlit app](https://routewise-ai.streamlit.app/) with an authorized viewer account. For a local copy, use Python 3.12.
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

## Ask RouteWise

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

## Explore the Machine Learning Lab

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

## Plan and compare a shipment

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

## Develop and test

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
