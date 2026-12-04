"""cgo: the HTML tables of the saved page, Ukrainian numbers, missing values, the overlap check."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from mriaka.config import load_config
from mriaka.ingest.sources import cgo as src

ROOT = Path(__file__).resolve().parents[1]
# The 5 tables of the real page, downloaded 2026-12-04 (the rest of the page and the style attributes removed).
PAGE = (ROOT / "tests/fixtures/cgo_2026-12-04.html").read_text(encoding="utf-8")
INGESTED = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


@pytest.fixture
def df(cfg):
    return src.to_frame(PAGE, cfg, INGESTED)


def value(df: pl.DataFrame, year, month, variable=src.TEMPERATURE, kind=src.OBSERVED) -> float | None:
    year_rule = pl.col("year").is_null() if year is None else pl.col("year") == year
    month_rule = pl.col("month").is_null() if month is None else pl.col("month") == month
    found = df.filter(year_rule & month_rule & (pl.col("variable") == variable) & (pl.col("kind") == kind))
    assert found.height <= 1
    return found["value"][0] if found.height else None


def test_values_from_the_page(df):
    assert value(df, 1881, 1) == -9.9  # the first cell of the long table
    assert value(df, 1881, None) == 5.6  # its year mean
    assert value(df, 2013, 1) == -4.3  # "-4,3": a comma decimal separator
    assert value(df, 2026, 11) == 3.4  # only in the single-year table
    assert value(df, 2026, 12) is None and value(df, 2026, None) is None  # the year is not over
    assert value(df, 2025, 3, src.PRECIPITATION) == 37.0
    assert value(df, None, 1, kind=src.NORMAL) == -3.2
    assert value(df, None, None, src.PRECIPITATION, src.NORMAL) == 618.0


def test_a_page_without_the_long_table_fails(cfg):
    with pytest.raises(ValueError, match="long temperature tables"):
        src.to_frame(PAGE.replace("<strong>I-XII</strong>", "<strong>Рік</strong>"), cfg, INGESTED)
