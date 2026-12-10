import json
from datetime import timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.education import openai_intent as ai
from src.education.assistant import offline_intent
from src.education.prediction_workflow import ATTRIBUTION, current_case, workflow_focus
from src.us_simulation import lab

APP = Path(__file__).resolve().parents[1] / "app.py"
QUESTIONS = [
    ("How did RouteWise predict this delivery time?", "workflow", "2022 cohort fit the models"),
    ("Which shipment details affected this prediction?", "inputs", ATTRIBUTION),
    ("Why was Ridge selected instead of the random forest?", "models", "0.889 vs 0.938 days"),
    ("What does the predicted interval mean?", "interval", "89.6%"),
    ("How should I interpret the delay risk?", "risk", "does not measure the chance of missing your Deliver by date"),
]


@pytest.mark.parametrize("question,focus,expected", QUESTIONS)
def test_workflow_question_recognition(question, focus, expected):
    assert workflow_focus(question) == focus
    assert offline_intent(question) == "prediction_workflow"


def analyze(app):
    next(button for button in app.button if button.label == "Analyze My Shipment").click().run()
    return app.switch_page("app_pages/ml_predictions.py").run()


def explore(app):
    app.radio(key="delivery_section").set_value("Model Lab & Methodology").run()
    return app.radio(key="research_area").set_value("Prediction Workflow").run()


def test_model_selector_reads_the_dashboard_without_changing_it():
    app = analyze(AppTest.from_file(APP, default_timeout=20).run())
    app.button(key="rw_delivery_UPS").click().run()
    app.radio(key="rw_service_delivery_UPS").set_value(("UPS", "GROUND")).run()
    app.selectbox(key="rw_weather_scenario").set_value("Snowstorm").run()
    before = app.session_state["education_result"].copy()
    shipment = app.session_state["shipment"].copy()
    _, case = current_case(shipment, before)

    next(button for button in app.button if button.label == "Explore prediction workflow").click().run()
    assert not app.exception
    assert app.radio(key="research_area").value == "Prediction Workflow"
    selector = next(field for field in app.selectbox if field.label == "Delivery-time model to explore")
    assert selector.value == "ridge"
    assert any(f"UPS Ground · Snowstorm · **{case['days']:.1f} modeled days**" in x.value for x in app.markdown)
    assert any(f"{case['delay_risk']:.1%} modeled service-deadline miss risk" in x.value for x in app.caption)

    selector.set_value("random_forest").run()
    assert any("Random forest · Evaluation only" in x.value for x in app.markdown)
    assert any("A current-shipment prediction is unavailable." in x.value for x in app.markdown)
    assert not any("modeled days**" in x.value for x in app.markdown)
    assert app.session_state["education_result"] == before
    assert app.session_state["shipment"] == shipment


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
    for question, _, expected in QUESTIONS:
        app.chat_input[0].set_value(question).run()
        assert not app.exception
        reply = app.session_state["guidance_messages"][-1][1]
        assert expected in reply
        assert f"Snowstorm. Ridge regression estimated {case['days']:.1f} days" in reply
        assert "Synthetic-data simulation" in reply
        if question == QUESTIONS[-1][0]:
            assert f"simulated deadline maps to {option['deadline']}" in reply
            assert f"Requested {requested}" in reply
    assert any(ai.OFFLINE in element.value for element in app.caption)


@pytest.mark.parametrize("success", [True, False])
def test_online_workflow_uses_one_bounded_request_and_keeps_the_local_facts(monkeypatch, tmp_path, success):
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
    assert set(context["selected_scenario"]) == {
        "service", "weather", "modeled_days", "interval_days", "modeled_service_deadline_risk",
    }
    assert all(private not in payload["input"] for private in (question, "90210", "80202", "weight", "shipping_date"))
    reply = app.session_state["guidance_messages"][-1][1]
    assert ATTRIBUTION in reply and "Synthetic-data simulation" in reply
    assert ("What the interval covers" in reply) is success
    if not success:
        assert any(ai.UNAVAILABLE in element.value for element in app.caption)


def test_online_cannot_add_an_unapproved_feature_claim(tmp_path):
    settings = ai.Settings(True, "fake", ai.MODEL, 5, str(tmp_path / "usage.db"))
    response = {"status": "completed", "output": [{"content": [{
        "type": "output_text", "text": json.dumps({"focus": "Weight added a day to this shipment."}),
    }]}]}
    with pytest.raises(ai.Unavailable):
        ai.add_prediction_context(settings, "session", "attempt", {"focus": "inputs"},
                                  lab.load_public_report(), "Local facts", transport=lambda *_: response)
