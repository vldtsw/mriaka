"""open_meteo_forecast: wide -> long of a real response."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from mriaka.config import load_config
from mriaka.ingest.sources import open_meteo_forecast as src

ROOT = Path(__file__).resolve().parents[1]
# A real answer saved on 2026-12-04: the config's 7 models and 11 variables, timezone=GMT, but 6 hours
# (start_hour=2026-12-10T22:00, end_hour=2026-12-11T03:00) instead of past_days/forecast_days, to keep it small.
# It contains the end of the UKMO horizon: every UKMO value is null from 2026-12-11T01:00.
PAYLOAD = json.loads((ROOT / "tests/fixtures/open_meteo_forecast_2026-12-10T22_2026-12-11T03.json").read_text())
INGESTED = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
HOURS, MODELS = 6, 7


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


def test_to_frame_of_a_real_response(cfg):
    df = src.to_frame(PAYLOAD, cfg, INGESTED)
    assert df.schema == pl.Schema(src.schema(cfg["sources"][src.NAME]["hourly"]))
    assert df.height == HOURS * MODELS - 3  # UKMO: 3 hours after its horizon are all null
    assert df["model"].unique(maintain_order=True).to_list() == sorted(cfg["sources"][src.NAME]["models"])
    gfs = df.filter(pl.col("model") == "gfs_seamless").row(0, named=True)
    assert gfs["time"] == datetime(2026, 12, 10, 22, 0, tzinfo=UTC)
    assert gfs["temperature_2m"] == -7.8
    assert (gfs["source"], gfs["grid_latitude"], gfs["grid_longitude"]) == ("open_meteo_forecast", 50.5, 30.5)
    assert gfs["ingested_at"] == INGESTED
