import json
import socket
import ssl
from email.message import Message
from http.client import IncompleteRead
from io import BytesIO
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

import pytest

from src.education import openai_intent as ai


PRIVATE = "private-test-detail"


@pytest.fixture
def settings(tmp_path):
    return ai.Settings(True, PRIVATE, ai.MODEL, 6, str(tmp_path / "usage.db"))


def stub_http(monkeypatch, *, body=b"", request_id="req_example_1", error=None, read_error=None):
    headers = Message()
    headers["X-Request-ID"] = request_id
    headers["Set-Cookie"] = PRIVATE
    response = BytesIO(body)
    response.status = 200
    response.headers = headers
    if read_error:
        response.read = Mock(side_effect=read_error)
    open_request = Mock(return_value=response, side_effect=error)
    monkeypatch.setattr(ai, "build_opener", lambda *_: Mock(open=open_request))
    return open_request


@pytest.mark.parametrize("model", ai.MODELS)
def test_connection_sends_documented_responses_schema_with_30_second_timeout(monkeypatch, settings, model):
    settings = ai.Settings(settings.enabled, settings.key, model, settings.cap, settings.ledger)
    open_request = stub_http(monkeypatch, body=json.dumps({
        "id": "resp_example",
        "object": "response",
        "status": "completed",
        "output": [{"type": "message", "role": "assistant", "status": "completed", "content": [
            {"type": "output_text", "text": '{"result":"ok"}', "annotations": []},
        ]}],
    }).encode())
    assert ai.test_connection(settings, "session", "check") == "ok"
    open_request.assert_called_once()
    assert open_request.call_args.kwargs == {"timeout": 30}
    request = open_request.call_args.args[0]
    assert request.full_url == "https://api.openai.com/v1/responses"
    assert request.get_method() == "POST"
    payload = json.loads(request.data)
    assert payload["model"] == model
    assert payload["input"] == "Connection check."
    assert payload["max_output_tokens"] == 64 and payload["store"] is False
    assert payload["text"]["format"] == {
        "type": "json_schema",
        "name": "routewise_connection",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"result": {"type": "string", "enum": ["ok"]}},
            "required": ["result"],
            "additionalProperties": False,
        },
    }
    assert PRIVATE.encode() not in request.data


@pytest.mark.parametrize(("problem", "expected"), [
    (TimeoutError(PRIVATE), "timed out"),
    (URLError(TimeoutError(PRIVATE)), "timed out"),
    (URLError(ssl.SSLCertVerificationError(PRIVATE)), "SSL/TLS"),
    (ssl.SSLError(PRIVATE), "SSL/TLS"),
    (URLError(socket.gaierror(PRIVATE)), "network"),
    (ConnectionResetError(PRIVATE), "network"),
])
def test_connection_sanitizes_transport_errors_and_does_not_retry(monkeypatch, settings, problem, expected):
    open_request = stub_http(monkeypatch, error=problem)
    with pytest.raises(ai.Unavailable, match=expected) as caught:
        ai.test_connection(settings, "session", "check")
    assert caught.value.state == ai.UNAVAILABLE
    assert PRIVATE not in str(caught.value)
    open_request.assert_called_once()


@pytest.mark.parametrize(("problem", "expected"), [
    (TimeoutError(PRIVATE), "timed out"),
    (IncompleteRead(PRIVATE.encode()), "HTTP transport error"),
])
def test_connection_keeps_provider_metadata_when_body_read_fails(monkeypatch, settings, problem, expected):
    stub_http(monkeypatch, read_error=problem)
    with pytest.raises(ai.Unavailable, match=expected) as caught:
        ai.test_connection(settings, "session", "check")
    assert "HTTP 200. OpenAI request ID req_example_1." in str(caught.value)
    assert PRIVATE not in str(caught.value)


@pytest.mark.parametrize(("body", "expected"), [
    (PRIVATE.encode(), "HTTP response body could not be parsed as JSON"),
    (b'"\xff"', "HTTP response body could not be parsed as JSON"),
    (b'{"output":[{"content":[{"type":"output_text","text":"private-test-detail"}]}]}',
     "structured output could not be parsed as JSON"),
    (b'{"output":[{"content":[{"type":"output_text","text":"{\\"result\\":\\"wrong\\"}"}]}]}',
     "unsupported Responses API payload"),
    (b'{"status":"incomplete","output":[]}', "did not complete the structured response"),
    (b'{"output":[{"content":[{"type":"refusal","refusal":"private-test-detail"}]}]}',
     "declined to return structured output"),
    (b'{"output":null}', "unsupported Responses API payload"),
    (b"x" * 65_537, "response exceeded the configured size limit"),
])
def test_connection_distinguishes_parsing_and_unsupported_payloads(monkeypatch, settings, body, expected):
    stub_http(monkeypatch, body=body)
    with pytest.raises(ai.Unavailable, match=expected) as caught:
        ai.test_connection(settings, "session", "check")
    assert "HTTP 200. OpenAI request ID req_example_1." in str(caught.value)
    assert PRIVATE not in str(caught.value)


@pytest.mark.parametrize("request_id", ["req_safe-123", "Bearer " + PRIVATE, "req_123\n" + PRIVATE])
def test_http_error_only_reports_status_and_validated_request_id(monkeypatch, settings, request_id):
    headers = Message()
    headers["X-Request-ID"] = request_id
    headers["Authorization"] = PRIVATE
    error_body = BytesIO(PRIVATE.encode())
    problem = HTTPError(ai.ENDPOINT, 429, PRIVATE, headers, error_body)
    stub_http(monkeypatch, error=problem)
    with pytest.raises(ai.Unavailable, match="quota") as caught:
        ai.test_connection(settings, "session", "check")
    message = str(caught.value)
    assert "HTTP 429." in message
    assert ("OpenAI request ID req_safe-123." in message) == (request_id == "req_safe-123")
    assert PRIVATE not in message
    assert error_body.tell() == 0


def test_sqlite_failure_is_sanitized_and_stops_before_network(settings, tmp_path):
    options = ai.Settings(True, settings.key, settings.model, settings.cap, str(tmp_path / PRIVATE / "usage.db"))
    transport = Mock()
    with pytest.raises(ai.Unavailable, match="SQLite budget ledger") as caught:
        ai.test_connection(options, "session", "check", transport=transport)
    assert caught.value.state == ai.UNAVAILABLE
    assert PRIVATE not in str(caught.value)
    transport.assert_not_called()
