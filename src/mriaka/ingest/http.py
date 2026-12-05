"""Shared HTTP layer for every source: one client, retry with backoff."""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from importlib.metadata import version
from typing import Any

import httpx

log = logging.getLogger(__name__)

BASE_DELAY_S = 1.0  # first backoff wait; then 2, 4, 8, ... seconds
MAX_DELAY_S = 60.0  # longest single wait (decision 2026-12-04)

# One User-Agent for every provider: the app name, its major.minor version and the repo link as the contact (MET
# Norway's terms ask for one). The version comes from the installed package, so it is written only in pyproject.toml.
USER_AGENT = f"mriaka/{'.'.join(version('mriaka').split('.')[:2])} (+https://github.com/vldtsw/mriaka)"


def make_client(provider: dict[str, Any]) -> httpx.Client:
    """Create the HTTP client for one provider, from its config.toml [providers.<provider>] section.

    Use it as a context manager: `with make_client(cfg["providers"]["open_meteo"]) as client:`.
    """
    return httpx.Client(
        headers={"User-Agent": USER_AGENT},
        timeout=provider["timeout_s"],
        follow_redirects=True,
    )


def get(
    client: httpx.Client,
    url: str,
    params: dict[str, Any],
    *,
    max_retries: int,
    headers: dict[str, str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    """GET url with params and return the response when it is 2xx or 304 Not Modified.

    The caller decides how to read the body (JSON, HTML, CSV.gz) and can read the headers
    (Open-Meteo: X-RateLimit-Cost; MET Norway: Expires, Last-Modified). 304 is returned, not raised:
    it is the normal answer to If-Modified-Since (MET Norway).

    - 429, 5xx, network errors (httpx.TransportError): retry, at most max_retries times, then raise.
      The wait is the server's Retry-After when it sends one, else exponential backoff with jitter,
      at most MAX_DELAY_S. A Retry-After longer than MAX_DELAY_S raises at once: retrying earlier
      than the server asks breaks its terms, and the next scheduled run tries again.
    - Other 4xx: a bug in our request; the same request gives the same answer, so raise at once,
      with the reason from the body (Open-Meteo: {"error": true, "reason": "..."}).
    """
    for attempt in range(max_retries + 1):
        retries_left = max_retries - attempt
        try:
            resp = client.get(url, params=params, headers=headers)
        except httpx.TransportError as exc:
            if not retries_left:
                raise
            wait = _backoff(attempt)
            log.warning("%s: %s; retry in %.1f s (%d left)", url, exc.__class__.__name__, wait, retries_left)
            sleep(wait)
            continue

        if resp.is_success or resp.status_code == httpx.codes.NOT_MODIFIED:
            return resp

        if resp.status_code != httpx.codes.TOO_MANY_REQUESTS and resp.status_code < 500:
            raise _status_error(resp, "not retried")

        if not retries_left:
            raise _status_error(resp, f"gave up after {max_retries} retries")
        asked = _retry_after_s(resp)
        if asked is not None and asked > MAX_DELAY_S:
            raise _status_error(resp, f"server asks to wait {asked:.0f} s, more than {MAX_DELAY_S:.0f} s")
        wait = asked if asked is not None else _backoff(attempt)
        log.warning("%s: HTTP %d; retry in %.1f s (%d left)", url, resp.status_code, wait, retries_left)
        sleep(wait)

    raise AssertionError("unreachable")  # every path above returns, raises or retries


def _backoff(attempt: int) -> float:
    """Exponential backoff with "equal jitter": half fixed, half random.

    Without jitter, many clients that failed together retry together and fail again.
    """
    delay = min(MAX_DELAY_S, BASE_DELAY_S * 2**attempt)
    return delay / 2 + random.uniform(0, delay / 2)


def _retry_after_s(resp: httpx.Response) -> float | None:
    """Seconds from a Retry-After header: either a number ("30") or an HTTP date; None if absent or invalid."""
    value = resp.headers.get("Retry-After")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError):
        return None


def _status_error(resp: httpx.Response, what: str) -> httpx.HTTPStatusError:
    """The error to raise, with the reason from an Open-Meteo JSON body ({"reason": ...}), else the body's start."""
    try:
        body = resp.json()
    except ValueError:
        body = None
    reason = body["reason"] if isinstance(body, dict) and "reason" in body else resp.text[:200]
    return httpx.HTTPStatusError(
        f"HTTP {resp.status_code} for {resp.request.url} ({what}): {reason}",
        request=resp.request,
        response=resp,
    )
