"""noaa_ghcnh: the kept columns of a real year file, text numbers, 404 years and the daily refresh."""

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


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(src.time, "sleep", lambda s: None)


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


def parquet(df: pl.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.write_parquet(buf)
    return buf.getvalue()


def sample_for(year: int) -> bytes:
    """The sample, moved to another year (for the refresh and backfill tests)."""
    raw = pl.read_parquet(io.BytesIO(SAMPLE))
    return parquet(raw.with_columns(pl.col("DATE").str.replace(r"^\d{4}", str(year))))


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


def test_a_row_without_any_kept_value_is_dropped(cfg):
    raw = pl.read_parquet(io.BytesIO(SAMPLE))
    empty = raw.head(1).with_columns(pl.lit(None).cast(raw.schema[v]).alias(v) for v in src.VARIABLES)
    content = parquet(pl.concat([raw, empty.with_columns(DATE=pl.lit("2026-12-03T00:00:00"))]))
    assert src.to_frame(content, cfg, INGESTED).height == 6


def test_a_text_that_is_not_a_number_fails(cfg):
    raw = pl.read_parquet(io.BytesIO(SAMPLE))
    content = parquet(
        raw.with_columns(
            pl.when(pl.int_range(pl.len()) == 0).then(pl.lit("VRB")).otherwise("wind_direction").alias("wind_direction")
        )
    )
    with pytest.raises(ValueError, match="not numbers.*VRB"):
        src.to_frame(content, cfg, INGESTED)


def test_two_rows_with_the_same_time_fail(cfg):
    raw = pl.read_parquet(io.BytesIO(SAMPLE))
    with pytest.raises(ValueError, match="same time"):
        src.to_frame(parquet(pl.concat([raw, raw.head(1)])), cfg, INGESTED)


def test_a_missing_column_fails(cfg):
    with pytest.raises(ValueError, match="no columns.*snow_depth"):
        src.to_frame(parquet(pl.read_parquet(io.BytesIO(SAMPLE)).drop("snow_depth")), cfg, INGESTED)


@respx.mock
def test_run_downloads_the_touched_year_and_is_idempotent(cfg):
    route = respx.get(src.url(cfg, 2026)).mock(return_value=httpx.Response(200, content=SAMPLE))
    for _ in range(2):
        src.run(cfg, today=date(2026, 12, 4))
    assert route.call_count == 2
    assert read_partition(cfg["storage"]["raw_root"], src.NAME, 2026).height == 6


@respx.mock
def test_in_early_january_a_new_year_without_a_file_is_skipped(cfg, capsys):
    respx.get(src.url(cfg, 2026)).mock(return_value=httpx.Response(200, content=SAMPLE))
    respx.get(src.url(cfg, 2027)).mock(return_value=httpx.Response(404))
    paths = src.run(cfg, today=date(2027, 1, 8))  # the window is 2026-12-04 .. 2027-01-03
    assert [p.parent.name for p in paths] == ["year=2026"]
    assert "year=2027 no file (404), skipped" in capsys.readouterr().out


@respx.mock
def test_no_file_for_any_year_fails(cfg):
    respx.get(src.url(cfg, 2026)).mock(return_value=httpx.Response(404))
    with pytest.raises(ValueError, match="no file for any"):
        src.run(cfg, today=date(2026, 12, 4))


@respx.mock
def test_backfill_writes_one_file_per_year(cfg):
    for year in (1881, 1882):
        respx.get(src.url(cfg, year)).mock(return_value=httpx.Response(200, content=sample_for(year)))
    paths = src.backfill(cfg, 1870, 1882)  # starts at start_date (1881)
    assert [p.parent.name for p in paths] == ["year=1881", "year=1882"]


@respx.mock
def test_rows_of_another_year_fail(cfg):
    respx.get(src.url(cfg, 2025)).mock(return_value=httpx.Response(200, content=SAMPLE))  # 2026 rows
    with pytest.raises(ValueError, match="other years"):
        src.backfill(cfg, 2025, 2025)
