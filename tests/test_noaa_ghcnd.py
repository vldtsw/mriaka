"""noaa_ghcnd: tenths -> °C / mm, flags kept, unknown elements, the monthly run."""

from __future__ import annotations

import gzip
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import polars as pl
import pytest
import respx

from mriaka.config import load_config
from mriaka.ingest.sources import noaa_ghcnd as src
from mriaka.ingest.storage import read_partition

ROOT = Path(__file__).resolve().parents[1]
# 35 real lines of by_station/UPM00033345.csv.gz (downloaded 2026-12-04): the first lines (1881), one line for
# every (element, M flag, Q flag, S flag) seen in the file, and the last lines (2025-08-24).
SAMPLE = (ROOT / "tests/fixtures/noaa_ghcnd_UPM00033345_sample.csv.gz").read_bytes()
LINES = gzip.decompress(SAMPLE).decode().splitlines()
INGESTED = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


def content(lines: list[str]) -> bytes:
    return gzip.compress(("\n".join(lines) + "\n").encode())


def value(df: pl.DataFrame, day: date, element: str) -> dict:
    return df.filter((pl.col("date") == day) & (pl.col("element") == element)).row(0, named=True)


def test_to_frame_of_real_lines(cfg):
    df = src.to_frame(SAMPLE, cfg, INGESTED)
    assert df.schema == pl.Schema(src.SCHEMA)
    assert df.height == len(LINES) == 35
    assert value(df, date(1881, 1, 1), "TMAX") | {"ingested_at": None} == {
        "date": date(1881, 1, 1),
        "element": "TMAX",
        "value": 2.2,  # 22 tenths of °C
        "unit": "°C",
        "m_flag": None,  # empty in the file
        "q_flag": None,
        "s_flag": "r",
        "obs_time": None,
        "source": "noaa_ghcnd",
        "station_id": "UPM00033345",
        "ingested_at": None,
    }
    assert value(df, date(1881, 1, 3), "TMAX")["value"] == -2.1
    assert df["date"].max() == date(2025, 8, 24)


def test_snow_depth_is_mm_and_flags_are_kept(cfg):
    df = src.to_frame(SAMPLE, cfg, INGESTED)
    snow = value(df, date(1973, 1, 17), "SNWD")
    assert (snow["value"], snow["unit"], snow["q_flag"]) == (1501.0, "mm", "G")  # failed the gap check: kept
    trace = value(df, date(1989, 12, 10), "PRCP")
    assert (trace["value"], trace["m_flag"], trace["q_flag"]) == (0.0, "T", "I")


def test_an_unknown_element_is_reported_and_not_stored(cfg, capsys):
    df = src.to_frame(content([*LINES, "UPM00033345,20250824,WESD,12,,,S,"]), cfg, INGESTED)
    assert df.height == 35
    assert "elements not stored: ['WESD']" in capsys.readouterr().out


def test_another_station_fails(cfg):
    with pytest.raises(ValueError, match="not UPM00033345"):
        src.to_frame(content([*LINES, "UPM00033347,20250824,TMAX,12,,,S,"]), cfg, INGESTED)


def test_a_repeated_date_and_element_fails(cfg):
    with pytest.raises(ValueError, match="repeat"):
        src.to_frame(content([*LINES, LINES[0]]), cfg, INGESTED)


@respx.mock
def test_run_overwrites_the_file(cfg):
    respx.get(cfg["sources"][src.NAME]["url"]).mock(return_value=httpx.Response(200, content=SAMPLE))
    for _ in range(2):
        src.run(cfg)
    assert read_partition(cfg["storage"]["raw_root"], src.NAME).height == 35
