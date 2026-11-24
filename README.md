# RouteWise-AI
Final Machine Learning Project: Focused on Routes and Logistics

## Shipment intake

Enter an origin, a destination, and a positive shipment weight in kilograms.
The app validates the entries and displays a summary for the current submission.
It has no storage or route recommendation backend.

Run the app in a Python virtual environment.

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Run the form tests.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```
