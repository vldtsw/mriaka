"""open_meteo_forecast: request params, wide -> long of a real response, data-quality rules, the hourly run."""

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
from mriaka.ingest.sources import open_meteo_forecast as src
from mriaka.ingest.storage import read_partition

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


def test_hours_after_a_model_horizon_are_dropped(cfg):
    ukmo = src.to_frame(PAYLOAD, cfg, INGESTED).filter(pl.col("model") == "ukmo_seamless")
    assert ukmo["time"].max() == datetime(2026, 12, 11, 0, 0, tzinfo=UTC)


def test_a_row_with_some_nulls_is_kept(cfg):
    # Like ECMWF at its horizon: temperature still there, rain and weather code already null.
    payload = set_model(PAYLOAD, "ecmwf_ifs025", None, hour=5, variables=["precipitation", "weather_code"])
    ecmwf = src.to_frame(payload, cfg, INGESTED).filter(pl.col("model") == "ecmwf_ifs025")
    assert ecmwf.height == HOURS
    last = ecmwf.row(-1, named=True)
    assert last["precipitation"] is None and last["temperature_2m"] is not None


def test_a_model_with_no_data_gives_a_warning_and_the_others_are_kept(cfg, capsys):
    df = src.to_frame(set_model(PAYLOAD, "jma_seamless", None), cfg, INGESTED)
    assert "WARNING model jma_seamless returned no data" in capsys.readouterr().out
    assert "jma_seamless" not in df["model"].to_list()
    assert df.height == HOURS * (MODELS - 1) - 3


def test_a_payload_with_no_data_from_any_model_fails(cfg):
    payload = PAYLOAD
    for model in cfg["sources"][src.NAME]["models"]:
        payload = set_model(payload, model, None)
    with pytest.raises(ValueError, match="no data from any model"):
        src.to_frame(payload, cfg, INGESTED)


def test_a_payload_not_in_utc_fails(cfg):
    payload = copy.deepcopy(PAYLOAD) | {"utc_offset_seconds": 7200, "timezone": "Europe/Kyiv"}
    with pytest.raises(ValueError, match="not UTC"):
        src.to_frame(payload, cfg, INGESTED)


def test_a_missing_column_fails(cfg):
    payload = copy.deepcopy(PAYLOAD)
    del payload["hourly"]["snowfall_gfs_seamless"]
    with pytest.raises(ValueError, match="snowfall_gfs_seamless"):
        src.to_frame(payload, cfg, INGESTED)


def test_with_one_model_the_columns_have_no_suffix(cfg):
    cfg["sources"][src.NAME]["models"] = ["gfs_seamless"]
    payload = copy.deepcopy(PAYLOAD)
    payload["hourly"] = {
        name.removesuffix("_gfs_seamless"): values
        for name, values in PAYLOAD["hourly"].items()
        if name == "time" or name.endswith("_gfs_seamless")
    }
    df = src.to_frame(payload, cfg, INGESTED)
    assert df.height == HOURS
    assert df["model"].unique().to_list() == ["gfs_seamless"]


@respx.mock
def test_run_overwrites_one_file_and_is_idempotent(cfg):
    route = respx.get(cfg["sources"][src.NAME]["url"]).mock(
        return_value=httpx.Response(200, json=PAYLOAD, headers={"X-RateLimit-Cost": "25.3"})
    )
    for _ in range(2):  # a second run must not add rows
        path = src.run(cfg)

    assert path == Path(cfg["storage"]["raw_root"]) / "source=open_meteo_forecast" / "data.parquet"
    assert read_partition(cfg["storage"]["raw_root"], src.NAME).height == HOURS * MODELS - 3
    params = route.calls.last.request.url.params
    assert params["models"] == ",".join(cfg["sources"][src.NAME]["models"])
    assert (params["past_days"], params["forecast_days"], params["timezone"]) == ("7", "16", "GMT")
