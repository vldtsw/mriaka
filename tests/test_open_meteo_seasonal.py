"""The "Months" sources: Ensemble (GEFS, GEM) and EC46 (member statistics), and SEAS5 (monthly anomalies)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import fmean

import polars as pl
import pytest

from mriaka.config import load_config
from mriaka.ingest import open_meteo as om
from mriaka.ingest.sources import open_meteo_ensemble as ensemble
from mriaka.ingest.sources import open_meteo_seasonal_seas5 as seas5

ROOT = Path(__file__).resolve().parents[1]
INGESTED = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def fixture(name: str) -> dict:
    """Real answers saved on 2026-12-04 ~12:00 UTC with the config's params; the daily ones are trimmed to their
    first 2 and last 2 days (every column kept). In the Ensemble answer every GEFS value is null on the last 2 days."""
    return json.loads((ROOT / f"tests/fixtures/{name}_2026-12-04.json").read_text())


ENSEMBLE, SEAS5 = fixture(ensemble.NAME), fixture(seas5.NAME)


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


def test_seas5_of_a_real_response(cfg):
    df = seas5.to_frame(SEAS5, cfg, INGESTED)
    assert df.schema == pl.Schema(seas5.schema(["temperature_2m_anomaly", "precipitation_anomaly"]))
    assert df["time"].to_list() == [date(2026, 12, 1), *[date(2027, m, 1) for m in range(1, 6)]]
    assert df["temperature_2m_anomaly"].to_list() == [1.3, 1.6, 2.1, 1.0, 1.0, 0.3]
    assert df["model"][0] == "ecmwf_seas5_ensemble_mean"
