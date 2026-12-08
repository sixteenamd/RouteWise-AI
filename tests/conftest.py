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
