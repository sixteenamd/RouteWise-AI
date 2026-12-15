import json
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

import pytest
import skops.io
from streamlit.testing.v1 import AppTest

from src.education import openai_intent as ai
from src.education.assistant import offline_intent
from app_pages.premium_comparison import compare
from src.education.prediction_workflow import (
    ATTRIBUTION, current_case, difference_text, duration_comparison, explore_duration, workflow_focus,
)
from src.us_simulation import lab

APP = Path(__file__).resolve().parents[1] / "app.py"
QUESTIONS = [
    ("How did RouteWise predict this delivery time?", "workflow", "2022 cohort fit the models"),
    ("Which shipment details affected this prediction?", "inputs", ATTRIBUTION),
    ("Why was Ridge selected instead of the random forest?", "models", "0.889 vs 0.938 days"),
    ("What does the predicted interval mean?", "interval", "89.6%"),
    ("How should I interpret the delay risk?", "risk", "does not measure the chance of missing your Deliver by date"),
    ("How do the models differ for this shipment?", "models", "Random forest − Ridge:"),
    ("What do MAE and interval coverage mean?", "metrics", "0.921 days MAE"),
]


@pytest.mark.parametrize("question,focus,expected", QUESTIONS)
def test_workflow_question_recognition(question, focus, expected):
    assert workflow_focus(question) == focus
    assert offline_intent(question) == "prediction_workflow"


def analyze(app):
    next(button for button in app.button if button.label == "Analyze My Shipment").click().run()
    return app.switch_page("app_pages/ml_predictions.py").run()


def explore(app):
    app.switch_page("app_pages/machine_learning_lab.py").run()
    return app.selectbox(key="lab_menu").set_value("Compare prediction models").run()


def test_methodology_and_chapters_distinguish_project_methods():
    app = explore(AppTest.from_file(APP, default_timeout=20).run())
    assert not app.exception
    assert any("No current reviewed prediction" in item.value for item in app.info)
    assert any(button.label == "5. Engineer model inputs" for button in app.button)
    app.selectbox(key="lab_menu").select("Technical methodology and sources").run()
    assert not app.exception
    assert any("did not run a hyperparameter search" in x.value for x in app.markdown)
    assert any("3,851 holdout deliveries" in x.value for x in app.markdown)
    assert any("public-profile bundle" in x.value for x in app.markdown)


def test_model_selector_explores_current_shipment_without_changing_rankings_or_saved_decisions(monkeypatch):
    monkeypatch.delenv("ROUTEWISE_HISTORY_DB", raising=False)
    app = analyze(AppTest.from_file(APP, default_timeout=20).run())
    app.button(key="rw_delivery_UPS").click().run()
    app.radio(key="rw_service_delivery_UPS").set_value(("UPS", "2ND_DAY_AIR")).run()
    shipment = app.session_state["shipment"]
    express = explore_duration(shipment, app.session_state["education_result"], "random_forest")
    app.radio(key="rw_service_delivery_UPS").set_value(("UPS", "GROUND")).run()
    clear_ground = explore_duration(shipment, app.session_state["education_result"], "random_forest")
    app.selectbox(key="rw_weather_scenario").set_value("Snowstorm").run()
    next(button for button in app.button if button.label == "Save shipment decision").click().run()
    history = app.session_state["education_ephemeral_history"]
    records = history.records()
    assert len(records) == 1
    before = deepcopy(app.session_state["education_result"])
    comparison = compare(before, [])
    shipment = app.session_state["shipment"].copy()
    _, case = current_case(shipment, before)

    next(button for button in app.button if button.label == "Explore the Machine Learning Lab").click().run()
    assert not app.exception
    app.switch_page("app_pages/machine_learning_lab.py").run()
    assert app.selectbox(key="lab_menu").value == "Compare prediction models"
    selector = next(field for field in app.selectbox if field.label == "Delivery-time model to explore")
    assert selector.value == "ridge"
    assert any(f"UPS Ground · Snowstorm · **{case['days']:.2f} modeled days**" in x.value for x in app.markdown)
    assert any(f"{case['delay_risk']:.1%} modeled service-deadline miss risk" in x.value for x in app.caption)
    ridge, candidate = duration_comparison(shipment, before)
    estimate = candidate.case["days"]
    assert express.option["service"] == "2ND_DAY_AIR"
    assert clear_ground.option["service"] == candidate.option["service"] == "GROUND"
    assert clear_ground.case["weather"] == "Clear" and candidate.case["weather"] == "Snowstorm"
    assert clear_ground.case["days"] != estimate
    difference = difference_text(ridge, candidate)
    assert any(difference == x.value for x in app.caption)
    assert any(f"**{estimate:.2f} modeled days**" in x.value for x in app.markdown)

    selector.set_value("random_forest").run()
    low, high = candidate.case["interval"]
    forest, report = lab.load_public_forest()
    production, _ = lab.load_public_simulation()
    assert forest[2] == report["interval_radius_days"]
    assert forest[2] != production["duration"][2]
    assert estimate != case["days"]
    assert high - estimate == pytest.approx(forest[2])
    assert case["interval"][1] - case["days"] == pytest.approx(production["duration"][2])
    assert candidate.case["delay_risk"] == case["delay_risk"]
    assert any("Random forest · Exploratory current shipment" in x.value for x in app.markdown)
    assert any(f"UPS Ground · Snowstorm · **{estimate:.2f} modeled days** · **{low:.2f}–{high:.2f} days**"
               in x.value for x in app.markdown)
    assert any("Random forest interval coverage · **89.0%**" in x.value for x in app.markdown)
    assert any(difference == x.value for x in app.caption)
    assert app.session_state["education_result"] == before
    assert compare(app.session_state["education_result"], []) == comparison
    assert app.session_state["shipment"] == shipment
    assert history.records() == records
    assert any("state reference distance" in item.value for item in app.caption)
    assert sum("Arrival window" in item.value for item in app.caption) == 2
    next(b for b in app.button if b.label == "Return to Delivery Dashboard").click().run()
    app.switch_page("app_pages/ml_predictions.py").run()
    assert not app.exception
    assert app.selectbox(key="rw_weather_scenario").value == "Snowstorm"
    assert app.session_state["education_result"] == before
    assert history.records() == records


def test_verified_metrics_remain_available_when_the_model_file_is_missing(monkeypatch, tmp_path):
    original = lab.BUNDLE.with_name("us_simulation_public") / "results.json"
    directory = tmp_path / "us_simulation_public"
    directory.mkdir()
    report = directory / "results.json"
    report.write_bytes(original.read_bytes())
    monkeypatch.setattr(lab, "BUNDLE", tmp_path / "us_simulation")
    assert lab.load_public_report()["duration_model"] == "ridge"
    with pytest.raises(FileNotFoundError):
        lab.load_public_simulation()
    # Isolate the missing-artifact check from the active model cached in earlier AppTest sessions.
    monkeypatch.setattr("app_pages.education_prediction.load_public_simulation", lambda: lab.load_public_simulation())

    app = analyze(AppTest.from_file(APP, default_timeout=20).run())
    assert app.error
    explore(app)
    assert any("2025 holdout MAE" in item.value for item in app.markdown)
    assert any("No current reviewed prediction is available" in item.value for item in app.info)

    report.write_text("{}")
    app.run()
    assert any("reviewed evaluation report is unavailable" in item.value for item in app.info)
    assert not any(field.label == "Delivery-time model to explore" for field in app.selectbox)


def test_offline_explanations_use_the_current_shipment_and_scenario(monkeypatch):
    monkeypatch.setenv("ROUTEWISE_AI_ENABLED", "false")
    app = analyze(AppTest.from_file(APP, default_timeout=20).run())
    app.selectbox(key="rw_weather_scenario").set_value("Snowstorm").run()
    requested = app.session_state["shipment"]["shipping_date"] + timedelta(days=2)
    app.date_input(key="rw_delivery_deadline_delivery").set_value(requested).run()
    saved = app.session_state["education_result"]
    shipment = app.session_state["shipment"]
    option, case = current_case(shipment, saved)
    assert current_case(shipment | {"weight": 17}, saved) is None
    app.switch_page("app_pages/recommendations.py").run()
    for question, focus, expected in QUESTIONS:
        app.chat_input[0].set_value(question).run()
        assert not app.exception
        reply = app.session_state["guidance_messages"][-1][1]
        assert expected in reply
        assert f"Snowstorm. Ridge regression estimated {case['days']:.2f} days" in reply
        assert "Synthetic-data simulation" in reply
        if focus == "risk":
            assert f"simulated deadline maps to {option['deadline']}" in reply
            assert f"Requested {requested}" in reply
    assert any(ai.OFFLINE in element.value for element in app.caption)


@pytest.mark.parametrize("model,label", [("ridge", "Ridge regression"), ("random_forest", "Random forest")])
@pytest.mark.parametrize("success", [True, False])
def test_online_workflow_uses_one_bounded_request_and_keeps_the_local_facts(monkeypatch, tmp_path, success, model, label):
    monkeypatch.setenv("ROUTEWISE_AI_ENABLED", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "fake-workflow-key")
    monkeypatch.setenv("ROUTEWISE_AI_BUDGET_DB", str(tmp_path / "usage.db"))
    monkeypatch.setenv("ROUTEWISE_AI_CAP_CENTS", "5")
    calls = []

    def mocked_transport(key, payload):
        calls.append(payload)
        if len(calls) == 2 and not success:
            raise TimeoutError
        content = {"result": "ok"} if len(calls) == 1 else {"focus": "interval"}
        return {"status": "completed", "output": [{"content": [
            {"type": "output_text", "text": json.dumps(content)},
        ]}]}

    monkeypatch.setattr(ai, "post", mocked_transport)
    app = analyze(AppTest.from_file(APP, default_timeout=20).run())
    if model == "random_forest":
        explore(app)
        app.selectbox(key="rw_exploration_duration_picker").set_value(model).run()
    app.switch_page("app_pages/recommendations.py").run()
    assert not calls
    next(button for button in app.button if button.label == "Test OpenAI connection").click().run()
    app.checkbox(key="routewise_ai_opt_in").check().run()
    question = "Which shipment details affected this prediction for 90210?"
    app.chat_input[0].set_value(question).run()
    assert len(calls) == 2
    payload = calls[-1]
    assert not payload["store"]
    assert payload["text"]["format"]["name"] == "routewise_prediction_context"
    context = json.loads(payload["input"])["context"]
    assert context["focus"] == "inputs"
    assert context["duration_model"] == label
    assert set(context["selected_scenario"]) == {
        "service", "weather", "modeled_days", "interval_days", "modeled_service_deadline_risk",
    }
    assert all(private not in payload["input"] for private in (question, "90210", "80202", "weight", "shipping_date"))
    reply = app.session_state["guidance_messages"][-1][1]
    assert f"{label} estimated" in reply and "Calibrated logistic regression separately" in reply
    assert ATTRIBUTION in reply and "Synthetic-data simulation" in reply
    assert ("What the interval covers" in reply) is success
    if not success:
        assert any(ai.UNAVAILABLE in element.value for element in app.caption)
    elif model == "random_forest":
        assert "89.0%" in reply and "44.2%" in reply


def test_online_cannot_add_an_unapproved_feature_claim(tmp_path):
    settings = ai.Settings(True, "fake", ai.MODEL, 5, str(tmp_path / "usage.db"))
    response = {"status": "completed", "output": [{"content": [{
        "type": "output_text", "text": json.dumps({"focus": "Weight added a day to this shipment."}),
    }]}]}
    with pytest.raises(ai.Unavailable):
        ai.add_prediction_context(settings, "session", "attempt", {"focus": "inputs"},
                                  lab.load_public_report(), "Local facts", transport=lambda *_: response)


def test_forest_recomputes_after_edit_and_assistant_uses_the_new_interval(monkeypatch):
    monkeypatch.setenv("ROUTEWISE_AI_ENABLED", "false")
    app = analyze(AppTest.from_file(APP, default_timeout=20).run())
    previous_shipment = deepcopy(app.session_state["shipment"])
    previous_dashboard = deepcopy(app.session_state["education_result"])
    previous = explore_duration(previous_shipment, previous_dashboard, "random_forest")
    explore(app)
    app.selectbox(key="rw_exploration_duration_picker").set_value("random_forest").run()

    app.switch_page("app_pages/shipment_input.py").run()
    next(field for field in app.text_input if field.label == "Destination ZIP code").set_value("78701")
    next(field for field in app.number_input if field.label == "Package weight (lb)").set_value(18)
    analyze(app)
    shipment = app.session_state["shipment"]
    dashboard = app.session_state["education_result"]
    assert shipment["destination_zip"] == "78701" and shipment["weight"] == 18
    assert dashboard["destination"] == "TX"
    assert explore_duration(shipment, previous_dashboard, "random_forest") is None
    current = explore_duration(shipment, dashboard, "random_forest")
    assert current.case["days"] != previous.case["days"]
    low, high = current.case["interval"]

    explore(app)
    assert app.selectbox(key="rw_exploration_duration_picker").value == "random_forest"
    assert any(f"**{current.case['days']:.2f} modeled days** · **{low:.2f}–{high:.2f} days**"
               in x.value for x in app.markdown)
    app.switch_page("app_pages/recommendations.py").run()
    app.chat_input[0].set_value("What does the random forest interval mean?").run()
    reply = app.session_state["guidance_messages"][-1][1]
    assert f"Random forest estimated {current.case['days']:.2f} days" in reply
    assert f"{low:.2f}–{high:.2f} day interval" in reply
    assert "89.0%" in reply and "44.2%" in reply and "Calibrated logistic regression separately" in reply
    app.chat_input[0].set_value("What do the metrics mean?").run()
    reply = app.session_state["guidance_messages"][-1][1]
    assert "Random forest scored 0.959 days MAE" in reply and "1.316 days RMSE" in reply
    assert "training-median baseline" in reply and "89.0%" in reply


def test_forest_missing_after_success_falls_back_in_the_ui_and_offline_assistant(monkeypatch, tmp_path):
    monkeypatch.setenv("ROUTEWISE_AI_ENABLED", "false")
    app = analyze(AppTest.from_file(APP, default_timeout=20).run())
    explore(app)
    app.selectbox(key="rw_exploration_duration_picker").set_value("random_forest").run()
    assert any("Random forest · Exploratory current shipment" in x.value for x in app.markdown)

    monkeypatch.setattr(lab, "FOREST_BUNDLE", tmp_path)
    app.run()
    assert not app.exception
    assert any("Random forest artifact unavailable" in x.value for x in app.warning)
    assert any("Ridge regression · Current shipment" in x.value for x in app.markdown)
    assert not any("Random forest · Exploratory current shipment" in x.value for x in app.markdown)
    assert not any("Random forest − Ridge:" in x.value for x in app.caption)
    app.switch_page("app_pages/recommendations.py").run()
    app.chat_input[0].set_value("How did RouteWise predict this delivery time?").run()
    reply = app.session_state["guidance_messages"][-1][1]
    assert "Random forest artifact unavailable" in reply
    assert "Ridge regression estimated" in reply
    assert "Random forest estimated" not in reply


@pytest.fixture
def forest_copy(monkeypatch, tmp_path):
    for filename in ("model.skops", "results.json"):
        (tmp_path / filename).write_bytes((lab.FOREST_BUNDLE / filename).read_bytes())
    monkeypatch.setattr(lab, "FOREST_BUNDLE", tmp_path)
    return tmp_path


def test_forest_reproduces_published_results_and_has_its_own_calibration():
    trained, report = lab.load_public_forest()
    parent = lab.load_public_report()
    assert report["selection_mae_days"] == pytest.approx(parent["selection_mae_days"]["random_forest"])
    old = parent["objectives"]["duration"]["other_duration_model"]
    assert report["holdout"]["mae_days"] == pytest.approx(old["mae_days"])
    assert report["holdout"]["rmse_days"] == pytest.approx(old["rmse_days"])
    assert report["interval_nominal_coverage"] == 0.9
    assert len(trained[0].steps[-1][1].estimators_) == 40
    assert trained[1] is None


@pytest.mark.parametrize("filename,error", [("results.json", "manifest checksum"), ("model.skops", "model checksum")])
def test_altered_forest_files_are_rejected_before_deserialization(monkeypatch, forest_copy, filename, error):
    path = forest_copy / filename
    path.write_bytes(path.read_bytes() + b"\n")

    def refuse_deserialization(*args, **kwargs):
        pytest.fail("An altered artifact must not be deserialized.")

    monkeypatch.setattr(lab.skops.io, "loads", refuse_deserialization)
    with pytest.raises(ValueError, match=error):
        lab.load_public_forest()


class UnreviewedModel:
    pass


def test_forest_loader_rejects_untrusted_types_even_when_hashes_match(monkeypatch, forest_copy):
    payload = skops.io.dumps(UnreviewedModel())
    (forest_copy / "model.skops").write_bytes(payload)
    report_path = forest_copy / "results.json"
    report = json.loads(report_path.read_bytes())
    report["model_sha256"] = sha256(payload).hexdigest()
    report_path.write_text(json.dumps(report))
    monkeypatch.setattr(lab, "FOREST_MANIFEST_DIGEST", sha256(report_path.read_bytes()).hexdigest())
    assert skops.io.get_untrusted_types(data=payload)
    with pytest.raises(skops.io.exceptions.UntrustedTypesFoundException):
        lab.load_public_forest()
