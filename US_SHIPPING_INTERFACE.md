# U.S. Shipping Planner and research views

Use **Shipment Planner** and **Delivery Dashboard** to compare services.
Open **Machine Learning Lab** for the U.S. Last-Mile Routing Research,
U.S. Delivery Simulation Lab and Historical Industry Research views.
The routing view uses the versioned `models/us_routing/research.json`
bundle and explains when that file is unavailable. It needs no raw Amazon
files, training or network requests at runtime.

**Historical Industry Research** uses a 24-row public aggregate extract of the PRC dashboard for product IDs 2, 3 and 42, with original fiscal year, quarter, reported on-time percentage and target. Values marked missing or no target are blank. The published JavaScript source was retrieved December 1, 2026, with SHA-256 `12048ecbf002864258362206a7b05f144b39bf9256205e437801c80e8f1a1ef4`. Parent and child products are not combined. These figures are historical product aggregates without shipment-level inference. [PRC dashboard](https://www.prc.gov/dash-deploy/) · [Published source bundle](https://www.prc.gov/dash-deploy/static/js/main.b0966e50.chunk.js)

**Ask RouteWise** supports offline explanations. See [API setup](API_SETUP.md)
for optional online configuration and privacy controls.

## Integrated review and deployment

PR #13 supplies the reviewed route bundle. The Streamlit view displays precomputed examples and aggregate scores, with the weaker whole-sequence Kendall tau result called out directly. Shipment Planner is the landing page. Use the Lab section menu to open any research view. The rollout does not need Amazon source downloads, carrier credentials, or OpenAI secrets.

For the private Streamlit Community Cloud app, retain `app.py` on `main` with Python 3.12. A clean Python 3.12 install using only `requirements.txt` starts the integrated app. Keep the tracked routing JSON, synthetic simulation bundle, and USPS reference CSV in the release. Scikit-learn and skops version pins support the checked-in simulation bundle and offline parcel workflow. Streamlit and some transitive dependencies are resolved at build time, so rerun the five-page smoke check after a new hosted build. Check that private sharing is still restricted in Streamlit and smoke-test with an authorized account after owner-approved release. Cloud checks establish local readiness. The hosted build and authenticated private app are outside this verification.

## Next improvements for U.S. customers

1. Make the carrier handoff useful today. Offer source-labeled links to official carrier quote tools alongside a copyable package summary. Let users enter quotes they obtained themselves. Compare like-for-like amounts, services, dates and commitments while visibly marking missing or user-entered values. Preserve the $0 shipping API budget and avoid collecting street addresses.
2. Explain packing and service trade-offs. Provide an auditable checklist for packaged dimensions and weight, tracking and insurance needs, drop-off deadlines and carrier-specific eligibility. Source any numeric rule from a dated official reference and explain whether it applies to the shipment.
3. Expand public historical context only when it can be reproduced. Curate dated USPS tables with service, zone, tier and weight inputs and keep them separate from live quotes. Leave parcel ETA and delay probabilities unavailable until suitable U.S. outcome data and independent validation exist. Keep route sequencing in research, since global sequence performance did not improve.
