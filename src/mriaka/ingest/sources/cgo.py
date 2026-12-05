"""ЦГО (Central Geophysical Observatory, Kyiv): the official monthly series of station 33345 and its 1991-2020 normals.

Settings: config.toml [sources.cgo] and its provider, [providers.cgo].
Storage: one file with everything, source=cgo/data.parquet; one row per (year, month, variable, kind).
Terms: use is allowed with a link to the source (site footer: «Використання матеріалів сайту можливе за умови
посилання на джерело інформації»).

What differs from the other sources:
- An HTML page for people, not data for programs. The tables are found by their header text, not by their position,
  so a new table on the page does not shift them.
- Numbers are text in Ukrainian style: a comma decimal separator since 2013 ("-4,3"), "-" or an empty cell for a
  missing value. Missing values are not stored (no row), so a null never means "0".
- What the page has (2026-12-04), and what is kept:
  - the long table «Середні місячні температури повітря … за багаторічний період»: monthly mean temperature
    1881..last year, plus the year mean;
  - one small table per recent year («2026», «2025»): monthly mean temperature and monthly precipitation, with the
    1991-2020 normals of both. The current year is only there (not in the long table), and precipitation exists only
    there (2 years). A year in both places must have the same temperatures, else parsing is wrong and the run fails;
  - records and wind tables: not used.
- Monthly only: used for the monthly charts and the official normal, not in the daily mean (decision 2026-12-04).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest.http import get, make_client
from mriaka.ingest.storage import write_partition

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "cgo"

MONTHS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
OBSERVED, NORMAL = "observed", "normal_1991_2020"
TEMPERATURE, PRECIPITATION = "temperature_mean", "precipitation_sum"
UNITS = {TEMPERATURE: "°C", PRECIPITATION: "mm"}

SCHEMA = {
    "year": pl.Int16(),  # null for a normal
    "month": pl.Int8(),  # 1..12; null = the whole year (the year mean or the year sum)
    "variable": pl.String(),
    "unit": pl.String(),
    "kind": pl.String(),  # observed | normal_1991_2020
    "value": pl.Float64(),
    "source": pl.String(),
    "station_id": pl.String(),  # WMO id, from the page: «31. Київ 33345»
    "ingested_at": pl.Datetime("us", "UTC"),
}
STATION_ID = "33345"

Row = tuple[int | None, int | None, str, str, float]  # (year, month, variable, kind, value)


class TableParser(HTMLParser):
    """Collect every <table> of a page as a list of rows; a row is the list of its cells' text."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.tables[-1].append([])
        elif tag in ("td", "th") and self.tables and self.tables[-1]:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None:
            self.tables[-1][-1].append(" ".join("".join(self._cell).split()))  # also turns &nbsp; into spaces
            self._cell = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def number(text: str) -> float | None:
    """A cell -> a number; "-" or an empty cell -> None. Anything else that is not a number fails."""
    text = text.strip()
    if text in ("", "-"):
        return None
    if not re.fullmatch(r"-?\d+([.,]\d+)?", text):
        raise ValueError(f"{NAME}: {text!r} is not a number")
    return float(text.replace(",", "."))


def month_values(year: int | None, variable: str, kind: str, cells: list[str]) -> list[Row]:
    """12 monthly cells + the year cell -> rows; a missing value gives no row."""
    if len(cells) != 13:
        raise ValueError(f"{NAME}: {variable} {kind} {year}: {len(cells)} cells, expected 13 (12 months + year)")
    rows = []
    for month, cell in zip([*range(1, 13), None], cells, strict=True):
        value = number(cell)
        if value is not None:
            rows.append((year, month, variable, kind, value))
    return rows


def long_table(tables: list[list[list[str]]]) -> list[Row]:
    """The table whose header is «Рік, I … XII, I-XII»: monthly mean temperature, one row per year since 1881."""
    found = [t for t in tables if t and t[0] == ["Рік", *MONTHS, "I-XII"]]
    if len(found) != 1:
        raise ValueError(f"{NAME}: found {len(found)} long temperature tables, expected 1")
    rows, years = [], []
    for cells in found[0][1:]:
        if not any(cells):  # the empty last row
            continue
        year = int(cells[0])
        years.append(year)
        rows += month_values(year, TEMPERATURE, OBSERVED, cells[1:])
    if years != list(range(years[0], years[-1] + 1)):
        raise ValueError(f"{NAME}: the long table's years are not one series without gaps")
    return rows


def year_tables(tables: list[list[list[str]]]) -> list[Row]:
    """The tables «Характеристика, норма, I … XII, Рік» of single years: temperature and precipitation + normals.

    In each table a normal row (its first cell names the variable) is followed by the year's row (its first cell is
    the year) and a deviation row (not stored: it is the difference of the two).
    """
    found = [t for t in tables if t and t[0][-14:] == ["норма", *MONTHS, "Рік"]]
    if not found:
        raise ValueError(f"{NAME}: no table of a single year found")
    rows: list[Row] = []
    for table in found:
        variable = None
        for cells in table[1:]:
            first = cells[0]
            if first.startswith("Середня місячна температура"):
                variable = TEMPERATURE
                rows += month_values(None, variable, NORMAL, cells[2:])
            elif first.startswith("Місячна кількість опадів"):
                variable = PRECIPITATION
                rows += month_values(None, variable, NORMAL, cells[2:])
            elif re.fullmatch(r"\d{4}", first) and variable is not None:
                rows += month_values(int(first), variable, OBSERVED, cells[1:])
            elif first != "відхилення":
                raise ValueError(f"{NAME}: unexpected row {cells[:3]} in a single-year table")
    return rows


def merge(long: list[Row], years: list[Row]) -> list[Row]:
    """The long table + what only the single-year tables have; the overlap must agree, the normals must agree."""
    by_key: dict[tuple, float] = {}
    for year, month, variable, kind, value in long:
        by_key[(year, month, variable, kind)] = value
    for year, month, variable, kind, value in years:
        key = (year, month, variable, kind)
        if key in by_key and by_key[key] != value:
            raise ValueError(f"{NAME}: {key} is {by_key[key]} in one table and {value} in another")
        by_key[key] = value
    return [(*key, value) for key, value in by_key.items()]


def fetch(client: httpx.Client, cfg: dict[str, Any]) -> httpx.Response:
    src = cfg["sources"][NAME]
    return get(client, src["url"], {}, max_retries=cfg["providers"][src["provider"]]["max_retries"])


def to_frame(html: str, cfg: dict[str, Any], ingested_at: datetime | None = None) -> pl.DataFrame:
    """Turn the page into rows (year, month, variable, unit, kind, value) with the explicit schema."""
    parser = TableParser()
    parser.feed(html)
    if STATION_ID not in html:
        raise ValueError(f"{NAME}: the page does not name station {STATION_ID}")
    rows = merge(long_table(parser.tables), year_tables(parser.tables))
    df = (
        pl.DataFrame(rows, schema={k: SCHEMA[k] for k in ("year", "month", "variable", "kind", "value")}, orient="row")
        .with_columns(
            unit=pl.col("variable").replace_strict(UNITS, return_dtype=pl.String()),
            source=pl.lit(NAME),
            station_id=pl.lit(STATION_ID),
            ingested_at=pl.lit(ingested_at or datetime.now(UTC), pl.Datetime("us", "UTC")),
        )
        .select(list(SCHEMA))
        .sort("kind", "variable", "year", "month", nulls_last=True)
    )
    if df.schema != pl.Schema(SCHEMA):
        raise ValueError(f"{NAME}: schema {df.schema} does not match the expected schema")
    return df


def run(cfg: dict[str, Any]) -> Path:
    """The monthly run: download the page, parse it, overwrite the one file (idempotent)."""
    src = cfg["sources"][NAME]
    with make_client(cfg["providers"][src["provider"]]) as client:
        resp = fetch(client, cfg)
    df = to_frame(resp.text, cfg)
    path = write_partition(df, cfg["storage"]["raw_root"], NAME)
    observed = (
        df.filter(pl.col("kind") == OBSERVED)
        .group_by("variable")
        .agg(first=pl.col("year").min(), last=pl.col("year").max(), rows=pl.len())
    )
    print(f"{NAME}: rows={df.height} file={path}", flush=True)
    for row in observed.sort("variable").iter_rows(named=True):
        print(f"{NAME}:   {row['variable']:<18} {row['first']}..{row['last']} rows={row['rows']}", flush=True)
    return path
