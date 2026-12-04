"""open_meteo_forecast: request params, wide -> long of a real response, data-quality rules, the hourly run."""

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


def set_model(payload: dict, model: str, value, hour: int | None = None, variables: list[str] | None = None) -> dict:
    """A copy of payload with the given variables (default: all) of one model set to value, in one hour or all."""
    payload = copy.deepcopy(payload)
    for name, values in payload["hourly"].items():
        variable = name.removesuffix(f"_{model}")
        if name != "time" and name.endswith(f"_{model}") and (variables is None or variable in variables):
            for h in range(len(values)) if hour is None else [hour]:
                values[h] = value
    return payload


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


def test_a_model_with_no_data_gives_a_warning_and_the_others_are_kept(cfg, capsys):
    df = src.to_frame(set_model(PAYLOAD, "jma_seamless", None), cfg, INGESTED)
    assert "WARNING model jma_seamless returned no data" in capsys.readouterr().out
    assert "jma_seamless" not in df["model"].to_list()
    assert df.height == HOURS * (MODELS - 1) - 3
