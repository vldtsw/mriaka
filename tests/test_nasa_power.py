"""nasa_power: fill values, a parameter that does not exist yet, whole-year requests and the daily refresh."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import polars as pl
import pytest
import respx

from mriaka.config import load_config
from mriaka.ingest.sources import nasa_power as src
from mriaka.ingest.storage import read_partition

ROOT = Path(__file__).resolve().parents[1]
# A real answer saved on 2026-12-04 for 2026-11-26..12-04 with the config's 9 parameters: the last 3 days are the
# fill value -999 in every parameter (lag), and solar radiation is -999 also on 11-30 and 12-01 (it lags longer).
PAYLOAD = json.loads((ROOT / "tests/fixtures/nasa_power_2026-11-26_2026-12-04.json").read_text())
INGESTED = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


def test_to_frame_of_a_real_response(cfg):
    df = src.to_frame(PAYLOAD, cfg, INGESTED)
    assert df.schema == pl.Schema(src.schema(cfg["sources"][src.NAME]["parameters"]))
    assert df["date"].to_list() == [date(2026, 11, d) for d in range(26, 31)] + [date(2026, 12, 1)]  # 3 days dropped
    first = df.row(0, named=True)
    assert (first["T2M"], first["PS"], first["ALLSKY_SFC_SW_DWN"]) == (-1.59, 100.68, 0.845)
    assert (first["time_standard"], first["request_sources"], first["api_version"]) == (
        "LST",
        "GEOSIT,FLASHFLUX,POWER",
        "v2.10.5",
    )
    assert (first["latitude"], first["longitude"], first["ingested_at"]) == (50.45, 30.52, INGESTED)


@respx.mock
def test_run_downloads_the_touched_years_whole_and_is_idempotent(cfg):
    route = respx.get(cfg["sources"][src.NAME]["url"]).mock(return_value=httpx.Response(200, json=PAYLOAD))
    for _ in range(2):
        paths = src.run(cfg, today=date(2026, 12, 4))
    assert [p.parent.name for p in paths] == ["year=2026"]
    assert read_partition(cfg["storage"]["raw_root"], src.NAME, 2026).height == 6
    params = route.calls.last.request.url.params
    assert (params["start"], params["end"]) == ("20260101", "20261204")  # the whole year up to today
    assert (params["community"], params["format"]) == ("RE", "JSON")
