# RouteWise-AI

RouteWise AI is a BSAN 750 machine learning project focused on shipping and logistics.
The first release collects domestic U.S. shipment details and displays a summary on
the Carrier Rate Comparison page. Live carrier quotes, ML cost predictions,
AI recommendations, and business analytics are planned for later releases.

## Run the app

Use Python 3.10 or newer. From the repository root, create and activate a virtual
environment, then install the dependencies and start Streamlit.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open the URL printed by Streamlit. Choose **Shipment Input** in the sidebar,
review or edit the default values, then select **Compare Shipping Options**.
Shipment details are kept in the current Streamlit session. The app requires no
API keys or environment variables.

## Run the tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

The suite covers validation, default values, session state, and page navigation.
`app_pages/` holds the five Streamlit pages. Shared validation and session state
live in `src/`.

## Team development and private preview

The team guide covers Cloud setup, feature branches, GitHub Actions checks,
suggested ownership, and private Streamlit Community Cloud deployment.
[Team workflow](TEAM_WORKFLOW.md)

## Historical ML experiments

The offline Olist pipelines predict delivery delay and purchase-to-delivery
duration for historical Brazilian marketplace orders. See the
[reproduction steps and results](OLIST_MODEL_RESULTS.md) and the
[optional OpenAI explanation plan](OPENAI_EXPLANATIONS_PLAN.md).

### U.S. delivery prediction research

The U.S. Delivery Prediction research view reports model availability. See the
[permissioned export contract and offline training guide](US_PREDICTION.md)
for the data needed to validate parcel duration and delay risk.

Explore the [U.S. Delivery Simulation Lab](US_SIMULATION.md) under ML Predictions
for a synthetic demonstration of duration, intervals, and deadline risk.
