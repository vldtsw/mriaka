"""http.get: what is retried and what is raised at once."""

from __future__ import annotations

import httpx
import pytest
import respx

from mriaka.ingest import http
from mriaka.ingest.http import get, take_problems

URL = "https://api.test/v1/archive"
PARAMS = {"latitude": 50.45}


@pytest.fixture
def waits():
    """The waits get() asked for; call() passes waits.append as the sleep function, so tests do not wait."""
    recorded: list[float] = []
    return recorded


def call(waits, max_retries=5):
    with httpx.Client() as client:
        return get(client, URL, PARAMS, max_retries=max_retries, sleep=waits.append)


@respx.mock
def test_429_then_ok_is_retried(waits):
    respx.get(URL).mock(side_effect=[httpx.Response(429), httpx.Response(200, json={"ok": True})])
    assert call(waits).json() == {"ok": True}
    assert len(waits) == 1


@respx.mock
def test_400_is_raised_at_once_with_the_reason(waits):
    body = {"error": True, "reason": "Cannot initialize WeatherVariable from invalid String value tempp"}
    route = respx.get(URL).mock(return_value=httpx.Response(400, json=body))
    with pytest.raises(httpx.HTTPStatusError, match="invalid String value tempp"):
        call(waits)
    assert route.call_count == 1
    assert waits == []


@respx.mock
def test_5xx_is_retried_max_retries_times_then_raised(waits):
    route = respx.get(URL).mock(return_value=httpx.Response(503, text="Service Unavailable"))
    with pytest.raises(httpx.HTTPStatusError, match="gave up after 2 retries"):
        call(waits, max_retries=2)
    assert route.call_count == 3
    assert len(waits) == 2


@respx.mock
def test_a_dead_server_is_given_up_after_the_budget_and_leaves_a_trace(waits, monkeypatch):
    # Without the budget every source of a dead provider waits for all its retries, and the job is stopped at 20 min.
    monkeypatch.setattr(http, "RETRY_BUDGET_S", -1.0)
    monkeypatch.setattr(http.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("192.0.2.1", 443))])
    route = respx.get(URL).mock(side_effect=httpx.ConnectTimeout("timed out"))
    take_problems()
    with pytest.raises(httpx.ConnectTimeout, match=r"192\.0\.2\.1; gave up after 1 tries"):
        call(waits)
    assert route.call_count == 1
    assert take_problems() == ["ConnectTimeout"]
