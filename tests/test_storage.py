"""Storage: atomic overwrite, idempotency, and the refresh window (including the January edge)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import polars as pl
import pytest

from mriaka.ingest.storage import partition_path, read_partition, refresh_years, replace_window, write_partition

SRC = "test_source"


def frame(rows: list[tuple[str, float]]) -> pl.DataFrame:
    """rows: (UTC time 'YYYY-MM-DD HH:MM', temperature)."""
    return pl.DataFrame(
        {
            "time": [datetime.fromisoformat(t).replace(tzinfo=UTC) for t, _ in rows],
            "temperature_2m": [v for _, v in rows],
        },
        schema={"time": pl.Datetime("us", "UTC"), "temperature_2m": pl.Float64},
    )


def utc(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def test_paths(tmp_path):
    assert partition_path(tmp_path, SRC, 2024) == tmp_path / f"source={SRC}" / "year=2024" / "data.parquet"
    assert partition_path(tmp_path, SRC) == tmp_path / f"source={SRC}" / "data.parquet"  # forecast: no year


def test_write_twice_gives_the_same_rows(tmp_path):
    df = frame([("2024-01-01 00:00", 1.0), ("2024-01-01 01:00", 2.0)])
    write_partition(df, tmp_path, SRC, 2024)
    write_partition(df, tmp_path, SRC, 2024)
    assert read_partition(tmp_path, SRC, 2024).equals(df)


def test_crash_during_write_keeps_the_old_file(tmp_path, monkeypatch):
    old = frame([("2024-01-01 00:00", 1.0)])
    path = write_partition(old, tmp_path, SRC, 2024)

    def broken_write(self, file, **kwargs):
        file.write_bytes(b"half a parquet file")  # what a crash mid-write leaves behind
        raise OSError("disk full")

    monkeypatch.setattr(pl.DataFrame, "write_parquet", broken_write)
    with pytest.raises(OSError, match="disk full"):
        write_partition(frame([("2024-01-01 00:00", 99.0)]), tmp_path, SRC, 2024)

    monkeypatch.undo()
    assert read_partition(tmp_path, SRC, 2024).equals(old)
    assert list(path.parent.iterdir()) == [path]  # no temp file left


def test_window_replaces_changes_and_deletes_and_keeps_the_rest(tmp_path):
    write_partition(
        frame([("2026-10-01 00:00", 5.0), ("2026-11-20 13:00", 1.0), ("2026-11-20 14:00", 2.0)]), tmp_path, SRC, 2026
    )
    # The source now returns a corrected 13:00 and no 14:00 any more.
    refreshed = frame([("2026-11-20 13:00", 1.5)])
    replace_window(refreshed, tmp_path, SRC, utc("2026-11-01 00:00"), utc("2026-12-01 00:00"))

    expected = frame([("2026-10-01 00:00", 5.0), ("2026-11-20 13:00", 1.5)])  # October is outside: kept
    assert read_partition(tmp_path, SRC, 2026).equals(expected)


def test_window_twice_is_idempotent(tmp_path):
    refreshed = frame([("2026-11-20 13:00", 1.5), ("2026-11-20 14:00", 2.5)])
    for _ in range(2):
        replace_window(refreshed, tmp_path, SRC, utc("2026-11-01 00:00"), utc("2026-12-01 00:00"))
    assert read_partition(tmp_path, SRC, 2026).equals(refreshed)


def test_january_window_rewrites_both_years(tmp_path):
    write_partition(frame([("2025-06-01 00:00", 20.0), ("2025-12-20 00:00", -1.0)]), tmp_path, SRC, 2025)
    refreshed = frame([("2025-12-20 00:00", -2.0), ("2026-01-05 00:00", -5.0)])

    paths = replace_window(refreshed, tmp_path, SRC, utc("2025-12-11 00:00"), utc("2026-01-11 00:00"))

    assert paths == [partition_path(tmp_path, SRC, 2025), partition_path(tmp_path, SRC, 2026)]
    assert read_partition(tmp_path, SRC, 2025).equals(frame([("2025-06-01 00:00", 20.0), ("2025-12-20 00:00", -2.0)]))
    assert read_partition(tmp_path, SRC, 2026).equals(frame([("2026-01-05 00:00", -5.0)]))


def test_window_end_is_excluded(tmp_path):
    # [.., 2026-01-01 00:00) touches 2025 only: no empty 2026 file is created.
    paths = replace_window(frame([("2025-12-31 23:00", 1.0)]), tmp_path, SRC, utc("2025-12-01"), utc("2026-01-01"))
    assert paths == [partition_path(tmp_path, SRC, 2025)]


def test_rows_outside_the_window_are_refused(tmp_path):
    with pytest.raises(ValueError, match="1 rows are outside the window"):
        replace_window(frame([("2026-10-01 00:00", 1.0)]), tmp_path, SRC, utc("2026-11-01"), utc("2026-12-01"))


@pytest.mark.parametrize(
    ("today", "lag", "years"),
    [
        (date(2026, 12, 4), 3, [2026]),
        (date(2026, 1, 10), 3, [2025, 2026]),  # 30 days back from 7 Jan: 9 Dec 2025
        (date(2026, 2, 3), 3, [2026]),  # 31 Jan .. 1 Jan: still one year
        (date(2026, 1, 2), 5, [2025]),  # the newest available day is still in 2025
    ],
)
def test_refresh_years(today, lag, years):
    assert refresh_years(today, lag) == years
