"""http.get: what is retried, how long it waits, and what is raised at once."""

from __future__ import annotations

import httpx
import pytest
import respx

from mriaka.ingest.http import MAX_DELAY_S, get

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
def test_network_error_is_retried(waits):
    respx.get(URL).mock(side_effect=[httpx.ConnectError("down"), httpx.Response(200)])
    assert call(waits).status_code == 200
    assert len(waits) == 1


@respx.mock
def test_5xx_gives_up_after_max_retries(waits):
    route = respx.get(URL).mock(return_value=httpx.Response(503))
    with pytest.raises(httpx.HTTPStatusError, match="gave up after 5 retries"):
        call(waits)
    assert route.call_count == 6  # 1 try + 5 retries
    assert len(waits) == 5


@respx.mock
def test_backoff_grows_and_stays_under_the_cap(waits):
    respx.get(URL).mock(return_value=httpx.Response(500))
    with pytest.raises(httpx.HTTPStatusError):
        call(waits, max_retries=8)
    # attempt n waits between 2**n / 2 and 2**n seconds, capped at MAX_DELAY_S
    for n, wait in enumerate(waits):
        full = min(MAX_DELAY_S, 2**n)
        assert full / 2 <= wait <= full


@respx.mock
def test_400_is_raised_at_once_with_the_reason(waits):
    body = {"error": True, "reason": "Cannot initialize WeatherVariable from invalid String value tempp"}
    route = respx.get(URL).mock(return_value=httpx.Response(400, json=body))
    with pytest.raises(httpx.HTTPStatusError, match="invalid String value tempp"):
        call(waits)
    assert route.call_count == 1
    assert waits == []


@respx.mock
def test_retry_after_is_followed(waits):
    respx.get(URL).mock(side_effect=[httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200)])
    call(waits)
    assert waits == [7.0]


@respx.mock
def test_retry_after_longer_than_the_cap_fails_at_once(waits):
    route = respx.get(URL).mock(return_value=httpx.Response(429, headers={"Retry-After": "3600"}))
    with pytest.raises(httpx.HTTPStatusError, match="server asks to wait 3600 s"):
        call(waits)
    assert route.call_count == 1


@respx.mock
def test_304_not_modified_is_returned(waits):
    respx.get(URL).mock(return_value=httpx.Response(304))
    assert call(waits).status_code == 304
