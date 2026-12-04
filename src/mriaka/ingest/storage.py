"""Shared storage layer: idempotent Parquet partitions under data/raw.

- atomic_write / write_partition: overwrite one whole file, atomically (temp file + rename).
- refresh_years: which year files a daily refresh must download again (sources that serve whole years cheaply).
- replace_window: the daily refresh of archives. Inside a time window, the stored rows are replaced
  by exactly what the source returns now (decision 2026-12-04): corrected values are updated, and
  rows the source no longer returns are deleted. Rows outside the window are kept.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

import polars as pl

TIME_COL = "time"


def partition_path(raw_root: Path, source: str, year: int | None = None) -> Path:
    """Archive: raw_root/source=<source>/year=<year>/data.parquet. Forecast (year=None): raw_root/source=<source>/data.parquet."""
    folder = Path(raw_root) / f"source={source}"
    if year is not None:
        folder /= f"year={year}"
    return folder / "data.parquet"


def atomic_write(path: Path, write: Callable[[Path], object]) -> Path:
    """Write a whole file with write(tmp_path), then swap it in; return path.

    The data goes to a temporary file in the same folder first; os.replace then swaps it in one step.
    A crash or a full disk leaves the old file as it was, never a half-written file.
    (The same folder matters: os.replace is atomic only inside one file system.)
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        write(tmp)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return path


def write_partition(df: pl.DataFrame, raw_root: Path, source: str, year: int | None = None) -> Path:
    """Write one whole partition, atomically, and return its path. Idempotent: the file is overwritten."""
    return atomic_write(partition_path(raw_root, source, year), df.write_parquet)


def read_partition(raw_root: Path, source: str, year: int | None = None) -> pl.DataFrame | None:
    """Read one partition; None if it does not exist yet."""
    path = partition_path(raw_root, source, year)
    return pl.read_parquet(path) if path.exists() else None


def refresh_years(today: date, lag_days: int, days: int = 30) -> list[int]:
    """The years that the last `days` available days touch; the newest available day is today - lag_days.

    For sources that serve one whole year cheaply (NASA POWER: one request; NOAA GHCNh: one file per year), the daily
    refresh downloads these years again and overwrites their files whole. Usually one year; in early January two.
    """
    last = today - timedelta(days=lag_days)
    first = last - timedelta(days=days - 1)
    return list(range(first.year, last.year + 1))


def replace_window(df: pl.DataFrame, raw_root: Path, source: str, start: datetime, end: datetime) -> list[Path]:
    """Replace the rows with start <= time < end in every year file the window touches; return the written paths.

    df is the source's full answer for the window (every model / point it has), with a UTC TIME_COL.
    The window is half-open, [start, end), so two windows that meet never both own the same hour.
    In early January the window spans two years: both year files are rewritten.
    Running it twice with the same df gives the same rows (idempotent).
    """
    in_window = (pl.col(TIME_COL) >= start) & (pl.col(TIME_COL) < end)
    outside = df.filter(~in_window).height
    if outside:
        raise ValueError(f"{source}: {outside} rows are outside the window [{start}, {end})")

    if end <= start:
        raise ValueError(f"{source}: empty window [{start}, {end})")
    last_year = (end - timedelta(microseconds=1)).year  # end itself is excluded: [.., 2027-01-01) is 2026 only
    written = []
    for year in range(start.year, last_year + 1):
        new = df.filter(pl.col(TIME_COL).dt.year() == year)
        old = read_partition(raw_root, source, year)
        if old is None and new.is_empty():
            continue
        parts = [old.filter(~in_window)] if old is not None else []
        merged = pl.concat([*parts, new], how="vertical").sort(TIME_COL, maintain_order=True)
        written.append(write_partition(merged, raw_root, source, year))
    return written
