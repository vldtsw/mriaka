"""cgo: the HTML tables of the saved page, Ukrainian numbers, missing values, the overlap check."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx
import polars as pl
import pytest
import respx

from mriaka.config import load_config
from mriaka.ingest.sources import cgo as src
from mriaka.ingest.storage import read_partition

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


def test_schema_and_counts(df):
    assert df.schema == pl.Schema(src.SCHEMA)
    # Temperature 1881..2025 from the long table: 145 x 13 values, 4 missing (1981 I and year, 1991 IV and year);
    # 2026 I..XI from the single-year table. Precipitation: 2025 (13) and 2026 (11). Normals: 13 each.
    counts = {(variable, kind): n for variable, kind, n in df.group_by("variable", "kind").len().iter_rows()}
    assert counts == {
        (src.TEMPERATURE, src.OBSERVED): 145 * 13 - 4 + 11,
        (src.PRECIPITATION, src.OBSERVED): 13 + 11,
        (src.TEMPERATURE, src.NORMAL): 13,
        (src.PRECIPITATION, src.NORMAL): 13,
    }
    assert (df["station_id"].unique().to_list(), df["ingested_at"].unique().to_list()) == (["33345"], [INGESTED])


def test_values_from_the_page(df):
    assert value(df, 1881, 1) == -9.9  # the first cell of the long table
    assert value(df, 1881, None) == 5.6  # its year mean
    assert value(df, 2013, 1) == -4.3  # "-4,3": a comma decimal separator
    assert value(df, 2026, 11) == 3.4  # only in the single-year table
    assert value(df, 2026, 12) is None and value(df, 2026, None) is None  # the year is not over
    assert value(df, 2025, 3, src.PRECIPITATION) == 37.0
    assert value(df, None, 1, kind=src.NORMAL) == -3.2
    assert value(df, None, None, src.PRECIPITATION, src.NORMAL) == 618.0


def test_a_missing_value_gives_no_row(df):
    assert value(df, 1981, 1) is None  # "-" on the page
    assert value(df, 1981, 2) == -2.2
    assert value(df, 1991, 4) is None
    assert value(df, 1991, 12) == -2.8


def test_units(df):
    assert dict(df.select("variable", "unit").unique().iter_rows()) == {src.TEMPERATURE: "°C", src.PRECIPITATION: "mm"}


@pytest.mark.parametrize(("text", "expected"), [("-4,3", -4.3), ("12.8", 12.8), ("0", 0.0), (" - ", None), ("", None)])
def test_number(text, expected):
    assert src.number(text) == expected


def test_a_cell_that_is_not_a_number_fails():
    with pytest.raises(ValueError, match="not a number"):
        src.number("12.8*")


def test_the_same_month_with_two_values_fails(cfg):
    # 2025 is in the long table and in its own table: they must agree.
    page = PAGE.replace("<td>2025</td>\n<td>2,1</td>", "<td>2025</td>\n<td>2,2</td>")  # in the long table
    assert page.count("<td>2,2</td>") == PAGE.count("<td>2,2</td>") + 1
    with pytest.raises(ValueError, match=r"\(2025, 1, 'temperature_mean', 'observed'\)"):
        src.to_frame(page, cfg, INGESTED)


def test_a_page_without_the_long_table_fails(cfg):
    with pytest.raises(ValueError, match="long temperature tables"):
        src.to_frame(PAGE.replace("<strong>I-XII</strong>", "<strong>Рік</strong>"), cfg, INGESTED)


@respx.mock
def test_run_overwrites_the_file(cfg):
    respx.get(cfg["sources"][src.NAME]["url"]).mock(return_value=httpx.Response(200, text=PAGE))
    for _ in range(2):
        src.run(cfg)
    assert read_partition(cfg["storage"]["raw_root"], src.NAME).height == 1892 + 24 + 26
