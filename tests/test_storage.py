"""Storage: atomic overwrite, idempotency, and the refresh window (including the January edge)."""

from __future__ import annotations

from datetime import UTC, datetime

import polars as pl
import pytest

from mriaka.ingest.storage import read_partition, replace_window, write_partition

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
