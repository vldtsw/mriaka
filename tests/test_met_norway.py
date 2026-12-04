"""met_norway: a real answer, and the conditional-request rules of the terms (Expires, If-Modified-Since, 304)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx

from mriaka.config import load_config
from mriaka.ingest.sources import met_norway as src
from mriaka.ingest.storage import read_partition

ROOT = Path(__file__).resolve().parents[1]
# A real answer saved on 2026-12-04 ~12:00 UTC, trimmed to 11 of its 90 time steps: the first 3, two of every
# shape (with or without next_1_hours / next_6_hours), and the last one (instant values only).
PAYLOAD = json.loads((ROOT / "tests/fixtures/met_norway_2026-12-04.json").read_text())
HEADERS = {"Last-Modified": "Fri, 04 Dec 2026 11:29:39 GMT", "Expires": "Fri, 04 Dec 2026 11:59:39 GMT"}
NOW = datetime(2026, 12, 4, 12, 17, tzinfo=UTC)


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


def response(status: int = 200, payload: dict | None = None, **headers) -> httpx.Response:
    """An answer with the real Last-Modified / Expires; a 304 has no body (payload None)."""
    return httpx.Response(status, json=payload, headers={**HEADERS, **headers})


@respx.mock
def test_first_run_has_no_if_modified_since_and_a_rerun_adds_no_rows(cfg):
    route = respx.get(cfg["sources"][src.NAME]["url"]).mock(return_value=response(200, PAYLOAD))
    src.run(cfg, NOW)
    request = route.calls.last.request
    assert "If-Modified-Since" not in request.headers
    assert "gzip" in request.headers["Accept-Encoding"]  # the terms require gzip support
    assert request.headers["User-Agent"].startswith("mriaka/")  # app name + contact link (terms)
    assert dict(request.url.params) == {"lat": "50.45", "lon": "30.52"}

    src.run(cfg, NOW.replace(hour=13))  # expired again: a new request, the same 11 rows
    assert read_partition(cfg["storage"]["raw_root"], src.NAME).height == 11


@respx.mock
def test_304_keeps_the_rows_and_renews_ingested_at_and_expires(cfg):
    route = respx.get(cfg["sources"][src.NAME]["url"])
    route.mock(return_value=response(200, PAYLOAD))
    src.run(cfg, NOW)
    before = read_partition(cfg["storage"]["raw_root"], src.NAME)

    later = NOW.replace(hour=13)
    route.mock(return_value=response(304, Expires="Fri, 04 Dec 2026 13:47:00 GMT"))
    src.run(cfg, later)
    assert route.calls.last.request.headers["If-Modified-Since"] == "Fri, 04 Dec 2026 11:29:39 GMT"
    after = read_partition(cfg["storage"]["raw_root"], src.NAME)
    assert after.drop("ingested_at", "expires").equals(before.drop("ingested_at", "expires"))
    assert after["ingested_at"].unique().to_list() == [later]
    assert after["expires"].unique().to_list() == [datetime(2026, 12, 4, 13, 47, tzinfo=UTC)]
