# RouteWise-AI

RouteWise AI is a BSAN 750 machine learning project focused on domestic U.S.
shipping and logistics. Enter parcel details, compare user-supplied carrier
quotes, and explore historical USPS analytics and offline shipping guidance.
Live carrier APIs and OpenAI are disabled.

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

## U.S. ML research

- [U.S. Last-Mile Routing](US_ROUTING_RESULTS.md) compares learned and heuristic
  stop sequences on historical Amazon routes.
- [U.S. Delivery Prediction](US_PREDICTION.md) documents the permissioned export
  and validation required for operational parcel duration and delay predictions.
- [U.S. Delivery Simulation Lab](US_SIMULATION.md) compares delivery-duration
  and deadline-risk scenarios using synthetic parcels.
- [Kaggle dataset review](US_KAGGLE_DATASETS.md) records which candidate sources
  support further research and what is needed to obtain them.

## Educational MVP

See [the educational walkthrough](EDUCATIONAL_MVP.md) for the interactive
predict, compare, save and ask workflow, plus history and advisory setup.

For dated USPS retail data, NWS weather coverage, reproducible simulation, and
paired synthetic evaluation, see [Public shipping data](PUBLIC_SHIPPING_DATA.md).

For interval-based requested delivery dates and the optional academic dataset v3,
see [Customer delivery deadlines](DELIVERY_DEADLINES.md).

## Presentation and academic submission

- [Presentation walkthrough and recovery steps](DEMO_GUIDE.md)
- [Manual OpenAI setup and budget controls](API_SETUP.md)
- [Estimated carrier map sources and reproduction](CARRIER_ROUTE_MAP.md)
- [Academic dataset, validation and reproduction](ACADEMIC_SUBMISSION.md)
