"""open_meteo_forecast: wide -> long of a real response."""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from mriaka.config import load_config
from mriaka.ingest.sources import open_meteo_forecast as src

ROOT = Path(__file__).resolve().parents[1]
# A real answer saved on 2026-12-05: the config's 7 models and 12 variables, timezone=GMT, but 6 hours
# (start_hour=2026-12-11T22:00, end_hour=2026-12-12T03:00) instead of past_days/forecast_days, to keep it small.
# It contains the end of the UKMO horizon: from 2026-12-12T01:00 every UKMO value is null except
# precipitation_probability (it goes on to 2026-12-15, GEM's past its horizon too). JMA has no probability at all.
PAYLOAD = json.loads((ROOT / "tests/fixtures/open_meteo_forecast_2026-12-11T22_2026-12-12T03.json").read_text())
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
    # Every row is kept: UKMO's 3 hours after its horizon still have a precipitation_probability.
    assert df.height == HOURS * MODELS
    assert df["model"].unique(maintain_order=True).to_list() == sorted(cfg["sources"][src.NAME]["models"])
    gfs = df.filter(pl.col("model") == "gfs_seamless").row(0, named=True)
    assert gfs["time"] == datetime(2026, 12, 11, 22, 0, tzinfo=UTC)
    assert (gfs["temperature_2m"], gfs["precipitation_probability"]) == (-5.4, 17.0)
    assert (gfs["source"], gfs["grid_latitude"], gfs["grid_longitude"]) == ("open_meteo_forecast", 50.5, 30.5)
    assert gfs["ingested_at"] == INGESTED
    ukmo = df.filter((pl.col("model") == "ukmo_seamless") & (pl.col("time").dt.hour() == 1)).row(0, named=True)
    assert (ukmo["temperature_2m"], ukmo["precipitation_probability"]) == (None, 35.0)
    assert df.filter(pl.col("model") == "jma_seamless")["precipitation_probability"].null_count() == HOURS


def test_an_hour_where_every_variable_is_null_is_dropped(cfg):
    """The hours after a model's horizon are not data: without UKMO's probability they are all null."""
    payload = copy.deepcopy(PAYLOAD)
    payload["hourly"]["precipitation_probability_ukmo_seamless"][3:] = [None] * 3
    df = src.to_frame(payload, cfg, INGESTED)
    assert df.height == HOURS * MODELS - 3
    assert df.filter(pl.col("model") == "ukmo_seamless")["time"].max() == datetime(2026, 12, 12, 0, 0, tzinfo=UTC)
