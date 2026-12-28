"""noaa_ghcnm: the Kyiv lines of the world file -> one row per month, flags kept, missing months left out."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import polars as pl

from mriaka.config import load_config
from mriaka.ingest.sources import noaa_ghcnm as src

ROOT = Path(__file__).resolve().parents[1]
# Real lines of ghcnm.tavg.v4 qcu (built 2026-12-27): one other station, then Kyiv 1812, 1813, 1845, 1880, 2026.
SAMPLE = (ROOT / "tests/fixtures/noaa_ghcnm_qcu_sample.tar.gz").read_bytes()


def test_to_frame_of_real_lines():
    df = src.to_frame(SAMPLE, load_config(ROOT / "config.toml"), datetime(2026, 12, 28, tzinfo=UTC))
    months = {year: n for year, n in df.group_by("year").len().iter_rows()}
    assert months == {1812: 11, 1813: 12, 1845: 5, 1880: 12, 2026: 11}

    def month(year: int, number: int) -> tuple:
        row = df.filter((pl.col("year") == year) & (pl.col("month") == number))
        return row.select("value", "dm_flag", "q_flag", "s_flag").row(0)

    assert month(1812, 2)[0] == -4.5  # January is missing: the values must not move by one month
    assert month(1813, 7)[:3] == (56.8, None, "R")  # a wrong value keeps NOAA's flag, for dbt
    assert month(2026, 8) == (26.5, None, "S", "P")
