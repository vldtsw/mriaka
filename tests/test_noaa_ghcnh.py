"""noaa_ghcnh: the kept columns of a real year file, text numbers, an empty file and the daily refresh."""

from __future__ import annotations

import io
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import polars as pl
import pytest
import respx

from mriaka.config import load_config
from mriaka.ingest.sources import noaa_ghcnh as src
from mriaka.ingest.storage import read_partition

ROOT = Path(__file__).resolve().parents[1]
# 7 real rows of GHCNh_UPI0000UKKK_2026.parquet (downloaded 2026-12-04), every one of its 329 columns: the first two
# rows, a calm wind (direction 999), rows with 12-hour precipitation, a METAR-like FM94_1 report, a "33345 NIL"
# SYNOP report with no value at all (2026-07-17 12:00; 6 such rows in the year), and the last row (2026-12-02 15:00).
# The NIL row is dropped, so 6 rows remain.
SAMPLE = (ROOT / "tests/fixtures/noaa_ghcnh_UPI0000UKKK_2026_sample.parquet").read_bytes()
INGESTED = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


def test_to_frame_of_a_real_file(cfg):
    df = src.to_frame(SAMPLE, cfg, INGESTED)
    assert df.schema == pl.Schema(src.SCHEMA)
    assert df.height == 6
    assert datetime(2026, 7, 17, 12, tzinfo=UTC) not in df["time"]  # the NIL report
    first = df.row(0, named=True)
    assert first["time"] == datetime(2026, 1, 1, 3, tzinfo=UTC)
    assert (first["temperature"], first["wind_direction"], first["report_type"]) == (-7.6, 260.0, "FM12")
    assert (first["station_id"], first["latitude"], first["longitude"]) == ("UPI0000UKKK", 50.4019, 30.4511)
    assert first["ingested_at"] == INGESTED
    assert df.filter(pl.col("time") == datetime(2026, 1, 1, 6, tzinfo=UTC))["precipitation_12_hour"][0] == 0.4
    calm = df.filter(pl.col("time") == datetime(2026, 1, 1, 15, tzinfo=UTC)).row(0, named=True)
    assert (calm["wind_direction"], calm["wind_speed"]) == (999.0, 0.0)  # kept as it is; dbt decides


@respx.mock
def test_run_downloads_the_touched_year_and_is_idempotent(cfg):
    route = respx.get(src.url(cfg, 2026)).mock(return_value=httpx.Response(200, content=SAMPLE))
    for _ in range(2):
        src.run(cfg, today=date(2026, 12, 4))
    assert route.call_count == 2
    assert read_partition(cfg["storage"]["raw_root"], src.NAME, 2026).height == 6


@respx.mock
def test_a_file_with_no_rows_keeps_the_stored_year(cfg):
    """An empty answer (all rows dropped or none sent) must not overwrite a year that is already stored."""
    respx.get(src.url(cfg, 2026)).mock(return_value=httpx.Response(200, content=SAMPLE))
    src.run(cfg, today=date(2026, 12, 4))
    empty = io.BytesIO()
    pl.read_parquet(io.BytesIO(SAMPLE)).clear().write_parquet(empty)
    respx.get(src.url(cfg, 2026)).mock(return_value=httpx.Response(200, content=empty.getvalue()))
    with pytest.raises(ValueError, match="no file with rows"):
        src.run(cfg, today=date(2026, 12, 4))
    assert read_partition(cfg["storage"]["raw_root"], src.NAME, 2026).height == 6
