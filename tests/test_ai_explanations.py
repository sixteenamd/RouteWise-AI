import json
from unittest.mock import Mock

import pytest

from src.ai_explanations import ExplanationError, RequestAllowance, explain

RESULT = {"days": 10.5, "mae_days": 3.63, "baseline_mae_days": 4.94}


def mocked_response(topic):
    return {"status": "completed", "output": [
        {"type": "message", "content": [
            {"type": "output_text", "text": json.dumps({"topic": topic})},
        ]},
    ]}


def test_explanation_uses_local_metrics_and_sends_only_question():
    transport = Mock(return_value=mocked_response("accuracy"))
    answer = explain("How accurate is it?", RESULT, key="mock", model="approved",
                     allowance=RequestAllowance(1), transport=transport)
    assert "3.63 days" in answer and "4.94 days" in answer
    body = transport.call_args.args[1]
    assert body["input"] == "How accurate is it?"
    assert body["model"] == "approved"
    assert body["store"] is False
    assert "3.63" not in json.dumps(body)


@pytest.mark.parametrize("response", [mocked_response("invented quote"), {}, {"status": "incomplete"}])
def test_untrusted_or_incomplete_provider_output_falls_back(response):
    answer = explain("What does it mean?", RESULT, key="mock", model="approved",
                     allowance=RequestAllowance(1), transport=Mock(return_value=response))
    assert "I can explain" in answer
    assert "invented quote" not in answer


def test_quota_and_missing_credentials_prevent_external_requests():
    transport = Mock(return_value=mocked_response("prediction"))
    allowance = RequestAllowance(1)
    with pytest.raises(ExplanationError, match="not configured"):
        explain("Question", RESULT, key="", model="approved", allowance=allowance, transport=transport)
    transport.assert_not_called()
    explain("Question", RESULT, key="mock", model="approved", allowance=allowance, transport=transport)
    with pytest.raises(ExplanationError, match="limit"):
        explain("Question", RESULT, key="mock", model="approved", allowance=allowance, transport=transport)
    transport.assert_called_once()


def test_process_limit_is_shared_and_resets_the_minute_window_only():
    now = [0]
    allowance = RequestAllowance(6, clock=lambda: now[0])
    assert all(allowance.reserve() for _ in range(5))
    assert not allowance.reserve()
    now[0] = 60
    assert allowance.reserve()
    assert not allowance.reserve()


@pytest.mark.parametrize("status,message", [(401, "configuration"), (429, "limiting"), (503, "unavailable")])
def test_status_errors_are_sanitized(status, message, monkeypatch):
    from src import ai_explanations

    connection = Mock()
    connection.getresponse.return_value.status = status
    monkeypatch.setattr(ai_explanations, "HTTPSConnection", Mock(return_value=connection))
    with pytest.raises(ExplanationError, match=message):
        ai_explanations.send_response("mock", {})
    connection.close.assert_called_once()
