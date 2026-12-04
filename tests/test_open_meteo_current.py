"""open_meteo_current: no models= in the request, the one-row schema of a real response, the hourly run."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx

from mriaka.config import load_config
from mriaka.ingest.sources import open_meteo_current as src
from mriaka.ingest.storage import read_partition

ROOT = Path(__file__).resolve().parents[1]
# A real answer saved on 2026-12-04 08:45 UTC: the config's 11 current= variables, no models=, timezone=GMT.
PAYLOAD = json.loads((ROOT / "tests/fixtures/open_meteo_current_2026-12-04.json").read_text())


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


@respx.mock
def test_run_sends_no_models_and_keeps_one_row(cfg):
    route = respx.get(cfg["sources"][src.NAME]["url"]).mock(
        return_value=httpx.Response(200, json=PAYLOAD, headers={"X-RateLimit-Cost": "1.1"})
    )
    for _ in range(2):  # a second run must not add rows
        src.run(cfg)

    assert read_partition(cfg["storage"]["raw_root"], src.NAME).height == 1
    params = route.calls.last.request.url.params
    # With models= the API would return the first model's value, not best_match (curl 2026-12-04).
    assert "models" not in params
    assert params["timezone"] == "GMT"
    assert params["current"] == ",".join(cfg["sources"][src.NAME]["current"])
