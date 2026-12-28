"""Shared HTTP layer for every source: one client, retry with backoff, one log line per answer.

Every problem (an error that was retried, a slow answer) is also kept in a list, which the runner takes after each
source (take_problems), so a source that succeeded on the third try still leaves a trace (problems.py)."""

from __future__ import annotations

import logging
import random
import socket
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
# A server that is up accepts a connection in well under a second. The provider's timeout_s is for the answer; with it
# for the connection too, two failed connections cost two minutes (2026-12-28).
CONNECT_TIMEOUT_S = 10.0
# No new try after this long in one get(): one dead server must not use up the 20 minutes of the job.
RETRY_BUDGET_S = 180.0

_problems: list[str] = []  # since the last take_problems()

# One User-Agent for every provider: the app name, its major.minor version and the repo link as the contact (MET
# Norway's terms ask for one). The version comes from the installed package, so it is written only in pyproject.toml.
USER_AGENT = f"mriaka/{'.'.join(version('mriaka').split('.')[:2])} (+https://github.com/vldtsw/mriaka)"


def make_client(provider: dict[str, Any]) -> httpx.Client:
    """Create the HTTP client for one provider, from its config.toml [providers.<provider>] section.

    Use it as a context manager: `with make_client(cfg["providers"]["open_meteo"]) as client:`.
    """
    return httpx.Client(
        headers={"User-Agent": USER_AGENT},
        timeout=httpx.Timeout(provider["timeout_s"], connect=CONNECT_TIMEOUT_S),
        follow_redirects=True,
    )


def take_problems() -> list[str]:
    """The problems since the last call, oldest first, e.g. ["ConnectTimeout", "HTTP 503", "slow answer"]."""
    taken = _problems.copy()
    _problems.clear()
    return taken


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
      than the server asks breaks its terms, and the next scheduled run tries again. No retry starts after
      RETRY_BUDGET_S either.
    - Other 4xx: a bug in our request; the same request gives the same answer, so raise at once,
      with the reason from the body (Open-Meteo: {"error": true, "reason": "..."}).
    """
    first_start = time.monotonic()
    for attempt in range(max_retries + 1):
        retries_left = max_retries - attempt
        start = time.monotonic()
        try:
            resp = client.get(url, params=params, headers=headers)
        except httpx.TransportError as exc:
            now = time.monotonic()
            kind = type(exc).__name__
            _problems.append(kind)
            what = f"{kind} after {now - start:.1f} s ({exc or 'no message'}){_connection_facts(exc, url)}"
            if not retries_left or now - first_start > RETRY_BUDGET_S:
                message = f"{url}: {what}; gave up after {attempt + 1} tries in {now - first_start:.0f} s"
                raise type(exc)(message, request=exc.request) from exc
            wait = _backoff(attempt)
            log.warning("%s: %s; retry in %.1f s (%d left)", url, what, wait, retries_left)
            sleep(wait)
            continue

        now = time.monotonic()
        took = now - start
        if resp.is_success or resp.status_code == httpx.codes.NOT_MODIFIED:
            log.info("%s: HTTP %d in %.1f s, %.0f KB", url, resp.status_code, took, len(resp.content) / 1024)
            # Half of the time the provider may take: the next step is a timeout.
            if client.timeout.read and took > client.timeout.read / 2:
                _problems.append("slow answer")
                log.warning("%s: slow answer, %.1f s (timeout %.0f s)", url, took, client.timeout.read)
            return resp
        _problems.append(f"HTTP {resp.status_code}")

        if resp.status_code != httpx.codes.TOO_MANY_REQUESTS and resp.status_code < 500:
            raise _status_error(resp, "not retried")

        if not retries_left or now - first_start > RETRY_BUDGET_S:
            raise _status_error(resp, f"gave up after {attempt} retries in {now - first_start:.0f} s")
        asked = _retry_after_s(resp)
        if asked is not None and asked > MAX_DELAY_S:
            raise _status_error(resp, f"server asks to wait {asked:.0f} s, more than {MAX_DELAY_S:.0f} s")
        wait = asked if asked is not None else _backoff(attempt)
        reason = _reason(resp)
        log.warning(
            "%s: HTTP %d after %.1f s (%s); retry in %.1f s (%d left)",
            *(url, resp.status_code, took, reason, wait, retries_left),
        )
        sleep(wait)

    raise AssertionError("unreachable")  # every path above returns, raises or retries


def _connection_facts(exc: httpx.TransportError, url: str) -> str:
    """Why a connection may have failed: did the name resolve, and to which addresses. "" for the other errors (the
    connection was there). "timed out" with an address = the server or the way to it did not answer."""
    if not isinstance(exc, httpx.ConnectTimeout | httpx.ConnectError):
        return ""
    host = httpx.URL(url).host
    try:
        found = {str(info[4][0]) for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except OSError as dns_error:
        return f", DNS of {host} fails: {dns_error}"
    return f", DNS of {host} works: {', '.join(sorted(found))}"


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


def _reason(resp: httpx.Response) -> str:
    """The reason in an Open-Meteo JSON body ({"reason": ...}), else the start of the body on one line."""
    try:
        body = resp.json()
    except ValueError:
        body = None
    return str(body["reason"]) if isinstance(body, dict) and "reason" in body else " ".join(resp.text[:200].split())


def _status_error(resp: httpx.Response, what: str) -> httpx.HTTPStatusError:
    """The error to raise, with the whole request and the server's reason."""
    return httpx.HTTPStatusError(
        f"HTTP {resp.status_code} for {resp.request.url} ({what}): {_reason(resp)}",
        request=resp.request,
        response=resp,
    )
