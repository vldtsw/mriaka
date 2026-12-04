"""The "Months" sources: Ensemble (GEFS, GEM) and EC46 (member statistics), and SEAS5 (monthly anomalies)."""

from __future__ import annotations

import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import fmean

import httpx
import polars as pl
import pytest
import respx

from mriaka.config import load_config
from mriaka.ingest import open_meteo as om
from mriaka.ingest.sources import open_meteo_ensemble as ensemble
from mriaka.ingest.sources import open_meteo_seasonal_ec46 as ec46
from mriaka.ingest.sources import open_meteo_seasonal_seas5 as seas5
from mriaka.ingest.storage import read_partition

ROOT = Path(__file__).resolve().parents[1]
INGESTED = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def fixture(name: str) -> dict:
    """Real answers saved on 2026-12-04 ~12:00 UTC with the config's params; the daily ones are trimmed to their
    first 2 and last 2 days (every column kept). In the Ensemble answer every GEFS value is null on the last 2 days."""
    return json.loads((ROOT / f"tests/fixtures/{name}_2026-12-04.json").read_text())


ENSEMBLE, EC46, SEAS5 = fixture(ensemble.NAME), fixture(ec46.NAME), fixture(seas5.NAME)


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


def test_ensemble_stats_of_a_real_response(cfg):
    df = ensemble.to_frame(ENSEMBLE, cfg, INGESTED)
    assert df.schema == pl.Schema(om.MEMBER_STATS_SCHEMA)
    # GEM: 4 days; GEFS: 2 days (its horizon ends before the last 2 days); 5 variables each.
    assert df.group_by("model").len().sort("model").rows() == [("gem_global_ensemble", 20), ("ncep_gefs05", 10)]
    row = df.filter(
        (pl.col("model") == "ncep_gefs05")
        & (pl.col("variable") == "temperature_2m_max")
        & (pl.col("time") == date(2026, 12, 4))
    ).row(0, named=True)
    # The same numbers from the raw answer: the control column and its 30 members.
    daily = ENSEMBLE["daily"]
    values = [v[0] for k, v in daily.items() if k.startswith("temperature_2m_max") and k.endswith("_ncep_gefs05")]
    assert len(values) == 31 == row["members"]
    assert row["mean"] == pytest.approx(fmean(values))
    assert (row["min"], row["max"]) == (min(values), max(values))
    assert (row["source"], row["grid_latitude"], row["ingested_at"]) == (ensemble.NAME, 50.5, INGESTED)


def test_ec46_has_no_model_suffix_and_51_members(cfg):
    df = ec46.to_frame(EC46, cfg, INGESTED)
    assert df["model"].unique().to_list() == ["ecmwf_ec46"]
    assert df["members"].unique().to_list() == [51]
    assert df.height == 4 * 5
    assert (df["grid_latitude"][0], df["grid_longitude"][0]) == (50.444965, 30.413792)  # another grid point


def test_member_columns_do_not_mix_variables_with_a_common_prefix():
    columns = [
        "temperature_2m_max",
        "temperature_2m_max_member01",
        "temperature_2m_mean",
        "temperature_2m_mean_member01",
    ]
    assert om.member_columns(columns, "temperature_2m_max", "ecmwf_ec46", ["ecmwf_ec46"]) == columns[:2]


def test_a_day_with_some_null_members_counts_only_the_others(cfg):
    payload = copy.deepcopy(EC46)
    payload["daily"]["temperature_2m_min_member07"][0] = None
    df = ec46.to_frame(payload, cfg, INGESTED)
    assert (
        df.filter((pl.col("variable") == "temperature_2m_min") & (pl.col("time") == date(2026, 12, 4)))["members"][0]
        == 50
    )


def test_an_unexpected_column_fails(cfg):
    payload = copy.deepcopy(EC46)
    payload["daily"]["snowfall_sum"] = [0.0] * 4
    with pytest.raises(ValueError, match="unexpected columns"):
        ec46.to_frame(payload, cfg, INGESTED)


def test_a_model_without_data_is_a_warning(cfg, capsys):
    payload = copy.deepcopy(ENSEMBLE)
    for k in payload["daily"]:
        if k.endswith("_ncep_gefs05"):
            payload["daily"][k] = [None] * 4
    df = ensemble.to_frame(payload, cfg, INGESTED)
    assert df["model"].unique().to_list() == ["gem_global_ensemble"]
    assert "WARNING model ncep_gefs05 returned no data" in capsys.readouterr().out


@respx.mock
@pytest.mark.parametrize(("module", "payload"), [(ensemble, ENSEMBLE), (ec46, EC46)])
def test_run_overwrites_the_file(cfg, module, payload):
    src = cfg["sources"][module.NAME]
    route = respx.get(src["url"]).mock(return_value=httpx.Response(200, json=payload))
    for _ in range(2):
        module.run(cfg)
    assert (
        read_partition(cfg["storage"]["raw_root"], module.NAME).height == module.to_frame(payload, cfg, INGESTED).height
    )
    params = route.calls.last.request.url.params
    assert params["models"] == ",".join(src["models"])
    assert params["daily"] == ",".join(src["daily"])
    assert params["timezone"] == "GMT"


def test_seas5_of_a_real_response(cfg):
    df = seas5.to_frame(SEAS5, cfg, INGESTED)
    assert df.schema == pl.Schema(seas5.schema(["temperature_2m_anomaly", "precipitation_anomaly"]))
    assert df["time"].to_list() == [date(2026, 12, 1), *[date(2027, m, 1) for m in range(1, 6)]]
    assert df["temperature_2m_anomaly"].to_list() == [1.3, 1.6, 2.1, 1.0, 1.0, 0.3]
    assert df["model"][0] == "ecmwf_seas5_ensemble_mean"


@respx.mock
def test_seas5_run_is_idempotent(cfg):
    respx.get(cfg["sources"][seas5.NAME]["url"]).mock(return_value=httpx.Response(200, json=SEAS5))
    for _ in range(2):
        seas5.run(cfg)
    assert read_partition(cfg["storage"]["raw_root"], seas5.NAME).height == 6
