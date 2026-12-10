import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.error import HTTPError

import pytest
from streamlit.testing.v1 import AppTest

from src.education import openai_intent as ai
from src.education.assistant import offline_intent
from src.education.assistant_history import historical_answer
from src.education.demo_history import AS_OF, new_demo_history
from src.education.tracking import tracking_records

APP = Path(__file__).resolve().parents[1] / "app.py"


def test_connection_and_routing_never_send_identifiers_and_bad_output_falls_back(tmp_path):
    settings = ai.Settings(True, "mock-secret", ai.MODEL, 6, str(tmp_path / "usage.db"))
    calls = []

    def fake(key, payload):
        calls.append(payload)
        field = next(iter(payload["text"]["format"]["schema"]["properties"]))
        result = {"result": "ok", "intent": "last_month_spend", "focus": "evidence_1"}
        return {"status": "completed", "output": [{"content": [{
            "type": "output_text", "text": json.dumps({field: result[field]}),
        }]}]}

    assert ai.test_connection(settings, "session", "run:connect", transport=fake) == "ok"
    question = "Does shipping to 123 Oak Street 80202 cost more for tracking number 1Z999XYZ? I am Alice."
    assert ai.choose_tool(settings, "session", "run:route", question, transport=fake) == "last_month_spend"
    local = "Your shipment evidence\nRecorded payment was $12.00 in 2026-11."
    explained = ai.describe_result(settings, "session", "run:explain", "last_month_spend", local, transport=fake)
    assert local in explained and explained.startswith("From the available evidence")
    serialized = json.dumps(calls)
    assert all(value not in serialized for value in ("123", "Oak", "80202", "1Z999XYZ", "Alice", "mock-secret", "12.00", "2026-11"))
    assert len(calls) == 3 and all(call["store"] is False and call["max_output_tokens"] == 64 for call in calls)
    with pytest.raises(ai.Unavailable) as error:
        ai.choose_tool(settings, "session", "run:route", question, transport=fake)
    assert error.value.state == ai.LIMIT and len(calls) == 3
    with pytest.raises(ai.Unavailable) as error:
        ai.choose_tool(settings, "session", "bad", question, transport=lambda *_: {"output": []})
    assert error.value.state == ai.UNAVAILABLE


def test_budget_reservation_is_atomic_and_failures_consume_reservations(tmp_path):
    settings = ai.Settings(True, "mock-secret", ai.MODEL, 2, str(tmp_path / "usage.db"))

    def fail(*_):
        raise TimeoutError("details should stay private")

    with pytest.raises(ai.Unavailable, match="timed out"):
        ai.test_connection(settings, "one", "failed", transport=fail)
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda i: ai.reserve(settings.ledger, 2, session=str(i), request_id=str(i)), range(8)))
    assert results.count(True) == 1
    with pytest.raises(ai.Unavailable) as error:
        ai.test_connection(settings, "another", "blocked", transport=fail)
    assert error.value.state == ai.LIMIT


@pytest.mark.parametrize(("http_code", "expected"), [(401, "rejected"), (404, "configured model"), (429, "quota")])
def test_status_uses_actionable_redacted_errors(tmp_path, http_code, expected):
    settings = ai.Settings(True, "mock-secret", ai.MODEL, 2, str(tmp_path / "usage.db"))

    def fail(*_):
        raise HTTPError("https://api.openai.com/v1/responses", http_code, "private detail", None, None)

    with pytest.raises(ai.Unavailable, match=expected) as error:
        ai.test_connection(settings, "one", "attempt", transport=fail)
    assert "private detail" not in str(error.value)


def test_summit_presentation_answers_compute_from_records():
    store = new_demo_history("story")
    records, tracking = store.records(), tracking_records(store)
    proposal = {"origin_zip": "90210", "destination_zip": "80202", "weight": 8, "length": 14, "width": 10, "height": 8,
                "shipping_date": date(2026, 12, 10)}
    prompts = {
        "How much did I spend on shipping last month?": "40 shipments",
        "What did I pay the last time I sent a similar package to Denver?": "most recent comparable paid shipment",
        "How accurate have RouteWise's delivery predictions been?": "240 recorded acceptance and delivery pairs",
        "How can I reduce my shipping costs without sacrificing delivery performance?": "most-used carrier",
        "Which packages are still in transit?": "6 shipments",
    }
    for question, expected in prompts.items():
        topic = offline_intent(question)
        assert expected in historical_answer(topic, question.casefold(), records, tracking, proposal, AS_OF)
    assert offline_intent("Which carrier can deliver my package by my requested date?") == "customer_deadline"


def test_ui_connection_requires_action_and_mocked_failure_keeps_local_guidance(monkeypatch, tmp_path):
    monkeypatch.setenv("ROUTEWISE_AI_ENABLED", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "private-test-key")
    monkeypatch.setenv("ROUTEWISE_AI_BUDGET_DB", str(tmp_path / "usage.db"))
    monkeypatch.setenv("ROUTEWISE_AI_CAP_CENTS", "5")
    calls = []

    def fake(key, payload):
        calls.append(payload)
        if len(calls) > 1:
            raise TimeoutError
        return {"status": "completed", "output": [{"content": [{"type": "output_text", "text": '{"result":"ok"}'}]}]}

    monkeypatch.setattr(ai, "post", fake)
    app = AppTest.from_file(APP, default_timeout=20).run()
    app.switch_page("app_pages/recommendations.py").run()
    assert not calls and any(ai.UNVERIFIED in item.value for item in app.caption)
    next(button for button in app.button if button.label == "Test OpenAI connection").click().run()
    assert len(calls) == 1 and any(ai.ONLINE in item.value for item in app.caption)
    app.run()
    assert len(calls) == 1
    app.checkbox(key="routewise_ai_opt_in").check().run()
    app.chat_input[0].set_value("How much did I spend on shipping last month?").run()
    assert len(calls) == 2 and not app.exception
    assert any(ai.UNAVAILABLE in item.value for item in app.caption)
    assert any("timed out" in item.value and "30 seconds" in item.value for item in app.warning)
    assert "No recorded payments" in app.session_state["guidance_messages"][-1][1]
    app.run()
    assert len(calls) == 2


def test_recommendation_explanation_sends_only_supplied_facts_and_rejects_bad_output(tmp_path):
    settings = ai.Settings(True, "mock-secret", ai.MODEL, 3, str(tmp_path / "usage.db"))
    calls = []
    def fake(key, payload):
        calls.append(payload)
        return {"status": "completed", "output": [{"content": [{
            "type": "output_text", "text": json.dumps({"explanation": "The selected service balances modeled speed and risk."})
        }]}]}
    facts = {"recommended_service": "FedEx 2Day", "reason": "Price was excluded.", "modeled_days": 2.0}
    assert "balances" in ai.explain_recommendation(settings, "session", "first", facts, transport=fake)
    assert json.loads(calls[0]["input"]) == facts
    assert calls[0]["store"] is False and calls[0]["max_output_tokens"] == 300
    with pytest.raises(ai.Unavailable):
        ai.explain_recommendation(settings, "session", "second", facts, transport=lambda *_: {"output": []})
