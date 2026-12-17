import socket

import pytest


@pytest.fixture(autouse=True)
def block_network_connections(monkeypatch):
    """The pytest suite uses local data and injected transports only."""

    def blocked(*args, **kwargs):
        pytest.fail("Tests must not open network connections.")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


@pytest.fixture(autouse=True)
def keep_automatic_weather_offline(monkeypatch):
    """UI tests inject weather responses. Transport has separate unit tests."""
    monkeypatch.setattr("app_pages.education_advisories.current_conditions", lambda endpoints: ({}, {}))
    monkeypatch.setattr("app_pages.education_route_map.cached_weather_layers", lambda: (None, None))


@pytest.fixture
def explanatory_transport(monkeypatch):
    """Keep the existing explanation assertions independent of the selection mock."""
    import json
    from dataclasses import asdict
    from src.education import analyst_tools as tools, openai_intent as ai

    def install(explain):
        def transport(key, payload):
            if payload.get("parallel_tool_calls") is False:
                context = json.loads(payload["input"])
                choice = tools.local_call(context["question"], None, context["prior"], context["fictional"])
                args = asdict(choice.query) if choice.query else {"topic": choice.topic}
                return {
                    "status": "completed",
                    "output": [
                        dict(
                            type="function_call",
                            call_id="call_test",
                            name="analyze_history" if choice.query else "routewise",
                            arguments=json.dumps(args),
                        )
                    ],
                }
            if isinstance(payload["input"], list):
                payload = payload | {"input": payload["input"][-1]["output"]}
            return explain(key, payload)

        monkeypatch.setattr(ai, "post", transport)
        return explain

    return install
