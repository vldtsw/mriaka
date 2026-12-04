"""open_meteo_current: no models= in the request, the one-row schema of a real response, the hourly run."""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import polars as pl
import pytest
import respx

from mriaka.config import load_config
from mriaka.ingest.sources import open_meteo_current as src
from mriaka.ingest.storage import read_partition

ROOT = Path(__file__).resolve().parents[1]
# A real answer saved on 2026-12-04 08:45 UTC: the config's 11 current= variables, no models=, timezone=GMT.
PAYLOAD = json.loads((ROOT / "tests/fixtures/open_meteo_current_2026-12-04.json").read_text())
INGESTED = datetime(2026, 12, 4, 9, 17, tzinfo=UTC)


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


def test_to_frame_of_a_real_response(cfg):
    df = src.to_frame(PAYLOAD, cfg, INGESTED)
    assert df.height == 1
    assert df.schema == pl.Schema(src.schema(cfg["sources"][src.NAME]["current"]))
    row = df.row(0, named=True)
    assert (row["time"], row["interval_s"]) == (datetime(2026, 12, 4, 8, 45, tzinfo=UTC), 900)
    assert (row["temperature_2m"], row["is_day"], row["weather_code"]) == (0.8, 1, 3)
    assert row["relative_humidity_2m"] == 85.0  # an int in the JSON, a float in the schema
    assert (row["source"], row["model"]) == ("open_meteo_current", "best_match")
    # best_match snaps Kyiv to another grid point than the 7 forecast models (50.5, 30.5).
    assert (row["grid_latitude"], row["grid_longitude"]) == (50.423317, 30.491209)


def test_a_payload_with_only_nulls_fails(cfg):
    payload = copy.deepcopy(PAYLOAD)
    payload["current"] |= {v: None for v in cfg["sources"][src.NAME]["current"]}
    with pytest.raises(ValueError, match="no data"):
        src.to_frame(payload, cfg, INGESTED)


def test_a_payload_not_in_utc_fails(cfg):
    payload = copy.deepcopy(PAYLOAD) | {"utc_offset_seconds": 7200, "timezone": "Europe/Kyiv"}
    with pytest.raises(ValueError, match="not UTC"):
        src.to_frame(payload, cfg, INGESTED)


def test_unexpected_keys_fail(cfg):
    payload = copy.deepcopy(PAYLOAD)
    del payload["current"]["snowfall"]
    with pytest.raises(ValueError, match="expected"):
        src.to_frame(payload, cfg, INGESTED)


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
