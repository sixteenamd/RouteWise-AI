"""Exercise the public-profile case study with the real pinned estimators and no network."""
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest
from streamlit.testing.v1 import AppTest

from app_pages.lab import predicts
from app_pages.lab.case_metrics import GUIDE
from src.education.assistant_knowledge import retrieve
from src.education.assistant_tools import collect, topic_for
from src.education.deadline import arrival_window
from src.education.prediction import DASHBOARD_WEATHER, evaluate_shipment, option_key, rank_options
from src.education.prediction_workflow import explore_duration, reviewed_forest_report
from src.ml_lab.case_study import SERVICES, comparison, example, inspect_fit, preview, reduction, trace
from src.us_simulation.lab import load_public_simulation
from src.validation import SHIPPING_PRIORITIES


@pytest.fixture(scope="module")
def bundle():
    return load_public_simulation()


def test_verify_cohorts_metrics_and_preview(bundle):
    models, report = bundle
    forest = reviewed_forest_report()
    assert report["intake"]["input_rows"] == 16000
    assert forest["rows"] == {"fit": 3853, "calibration": 3845, "selection": 3853, "holdout": 3851, "stress": 3845}
    for result in report["objectives"].values():
        for key, count in result["rows"].items():
            assert count == forest["rows"][key]
    table = comparison(report)
    assert table.loc["Ridge"].round(3).tolist() == [.889, .921, 1.276]
    assert table.loc["Random forest"].round(3).tolist() == [.938, .959, 1.316]
    assert table.loc["Training median"].iloc[1:].round(3).tolist() == [1.688, 2.054]
    assert reduction(table, "Holdout MAE", "Training median") == pytest.approx(.454, abs=.001)
    assert round(models["duration"][2], 3) == 2.041
    for source, coverage in [(report["objectives"]["duration"], [.896, .460]), (forest, [.890, .442])]:
        assert [round(source[k]["interval_holdout_coverage"], 3) for k in ("holdout", "stress")] == coverage
    frame = preview(report["config"])
    assert len(frame) == 100 and "shipment_id" not in frame
    assert frame.accepted_at.dt.year.eq(2022).all()
    assert frame.loc[frame.status != "delivered", ["deadline_missed", "duration_days"]].isna().all().all()


@pytest.mark.parametrize("weather", DASHBOARD_WEATHER)
def test_trace_terms_risk_and_calendar_match_dashboard(bundle, weather):
    models, _ = bundle
    p = example()
    options = evaluate_shipment(models, p, "CA", "CO")
    for service, pair in SERVICES.items():
        run = trace(models, p, service, weather)
        chosen = next(o for o in options if option_key(o) == pair)
        assert run.case == chosen["scenarios"][weather]
        assert run.window == arrival_window(p["shipping_date"], run.case["interval"])
        assert (run.ranked, run.reason) == rank_options(options, (), p, None)
        detail = inspect_fit(models, run)
        assert detail["features"]["weight_oz"] == 128
        assert detail["alpha"] == 10
        terms = detail["terms"]
        total = detail["intercept"] + (terms.Coefficient * terms.Transformed).sum()
        assert max(0, total) == pytest.approx(run.case["days"])
        z = detail["score"] * detail["slope"] + detail["offset"]
        assert 1 / (1 + np.exp(-z)) == pytest.approx(run.case["delay_risk"])
    forest = explore_duration(p, run.dashboard(), "random_forest")
    assert forest.model == "random_forest" and forest.case["weather"] == weather
    assert forest.case["interval"][1] - forest.case["days"] == pytest.approx(1.98313, abs=.00001)


def test_only_decisions_change_for_deadline_and_priority(bundle):
    models, _ = bundle
    p = example()
    before = deepcopy(p)
    first = trace(models, p)
    for priority in SHIPPING_PRIORITIES:
        same_day = p | {"priority": priority, "deliver_by": p["shipping_date"]}
        revised = trace(models, same_day)
        assert first.case == revised.case and first.window == revised.window
        assert revised.deadline != first.deadline
        assert revised.ranked == rank_options(first.options, (), same_day, None)[0]
    assert not trace(models, p | {"deliver_by": p["shipping_date"]}).ranked
    assert trace(models, p | {"weight": 2.}).case != first.case
    assert trace(models, p | {"destination_zip": "10001"}).destination == "NY"
    for bad in ({"origin_zip": "99999"}, {"weight": 21}, {"length": 25},
                {"deliver_by": p["shipping_date"] - timedelta(days=1)}):
        with pytest.raises(ValueError):
            trace(models, p | bad)
    assert p == before


def open_case(saved=None, dashboard=None):
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py", default_timeout=35).run()
    if saved:
        app.session_state["shipment"] = deepcopy(saved)
        app.session_state["education_result"] = deepcopy(dashboard)
    app.switch_page("app_pages/machine_learning_lab.py").run()
    next(btn for btn in app.button if btn.label == predicts.TITLE).click().run()
    assert not app.exception and not app.warning
    assert app.selectbox(key="lab_menu").value == predicts.TITLE
    return app


def switch(app, name):
    app.radio(key="rw_priority_case").set_value(name).run()
    assert not app.exception and not app.warning


def test_offline_walkthrough_and_all_views(monkeypatch):
    monkeypatch.setenv("ROUTEWISE_AI_ENABLED", "false")
    app = open_case()
    assert app.subheader[0].value == "Follow a RouteWise Prediction"
    assert len([e for e in app.expander if e.label[:2].isdigit()]) == 10
    assert "shipment" not in app.session_state
    app.selectbox(key="case_ask").select(predicts.PROMPTS[2]).run()
    assert any("Brier" in block.value for block in app.text)
    for view in predicts.VIEWS:
        switch(app, view)
        if view == "Models":
            for option in ("Logistic risk", "Ridge vs forest"):
                next(w for w in app.radio if w.label == "Inspect").set_value(option).run()
                assert not app.exception and not app.warning
        if view == "Data & training":
            for option in ("Outcomes", "Feature dictionary"):
                next(w for w in app.radio if w.label == "Preview").set_value(option).run()
                assert not app.exception and not app.warning
        if view == "Metrics guide":
            for key in GUIDE:
                app.selectbox(key="case_metric").select(key).run()
                assert not app.exception and not app.warning, key
        if view == "What if?":
            for field in app.selectbox(key="case_axis").options:
                app.selectbox(key="case_axis").select(field).run()
                assert not app.exception and not app.warning, field
    assert "education_result" not in app.session_state
    assert "shipment" not in app.session_state and "carrier_quotes" not in app.session_state
    assert not app.get("progress")


def test_forest_failure_and_isolated_saved_copy(monkeypatch, bundle):
    p = example() | {"weight": 5., "origin_zip": "77002", "priority": "Fastest"}
    result = trace(bundle[0], p, "UPS Ground", "Heavy rain").dashboard()
    app = open_case(p, result)
    app.toggle(key="case_saved").set_value(True).run()
    assert app.number_input(key="case_weight").value == 5.
    assert app.selectbox(key="case_service").value == "UPS Ground"
    assert app.selectbox(key="case_weather").value == "Heavy rain"
    app.number_input(key="case_weight").set_value(3.).run()
    app.radio(key="case_priority").set_value("Cheapest").run()
    app.selectbox(key="case_weather").select("Snowstorm").run()
    switch(app, "Models")

    def refused():
        raise ValueError("bad digest")

    monkeypatch.setattr("src.education.prediction_workflow.load_public_forest", refused)
    next(w for w in app.radio if w.label == "Inspect").set_value("Ridge vs forest").run()
    assert not app.exception and "could not be verified" in app.warning[0].value
    switch(app, "Walkthrough")
    assert app.number_input(key="case_weight").value == 3.
    app.text_input(key="case_origin_zip").set_value("123").run()
    assert app.warning and not app.subheader
    app.button(key="case_reset").click().run()
    assert not app.exception and not app.warning
    assert app.number_input(key="case_weight").value == 5.
    assert app.session_state["shipment"] == p and app.session_state["education_result"] == result


def test_ask_routewise_can_find_case_and_prompts(bundle):
    assert any(s.section == predicts.TITLE for s in retrieve("How RouteWise AI predicts"))
    p = example()
    result = trace(bundle[0], p).dashboard()
    for q, marker in zip(predicts.PROMPTS, ("2022", "0.889", "Brier", "dimensions", "89.6%",
                                          "Severe regional disruption", "permissioned")):
        ev = collect(topic_for(q, None), q, shipment=p, result=result)
        assert marker.lower() in ev.local_text.lower(), q
