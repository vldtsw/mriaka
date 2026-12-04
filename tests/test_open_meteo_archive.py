"""open_meteo_archive: request params, schema of a real response, data-quality rules, backfill."""

from __future__ import annotations

import copy
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest
import respx

from mriaka.config import load_config
from mriaka.ingest.sources import open_meteo_archive as src
from mriaka.ingest.storage import read_partition, write_partition

ROOT = Path(__file__).resolve().parents[1]
# A real answer for 2024-01-01..02, saved on 2026-12-04 (11 variables, era5, timezone=GMT).
PAYLOAD = json.loads((ROOT / "tests/fixtures/open_meteo_archive_2024-01-01_02.json").read_text())
INGESTED = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


def test_to_frame_of_a_real_response(cfg):
    df = src.to_frame(PAYLOAD, cfg, INGESTED)
    assert df.height == 48
    assert df.schema == pl.Schema(src.schema(cfg["sources"][src.NAME]["hourly"]))
    first = df.row(0, named=True)
    assert first["time"] == datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
    assert first["temperature_2m"] == -2.5
    assert first["relative_humidity_2m"] == 94.0  # an int in the JSON, a float in the schema
    assert (first["source"], first["model"]) == ("open_meteo_archive", "era5")
    assert (first["grid_latitude"], first["grid_longitude"]) == (50.5, 30.5)
    assert first["ingested_at"] == INGESTED


def test_all_null_hours_are_dropped(cfg):
    payload = copy.deepcopy(PAYLOAD)
    for name, values in payload["hourly"].items():
        if name != "time":
            values[0] = None
    assert src.to_frame(payload, cfg, INGESTED).height == 47


def test_a_payload_with_only_nulls_fails(cfg):
    payload = copy.deepcopy(PAYLOAD)
    for name, values in payload["hourly"].items():
        if name != "time":
            payload["hourly"][name] = [None] * len(values)
    with pytest.raises(ValueError, match="no data"):
        src.to_frame(payload, cfg, INGESTED)


def test_unexpected_columns_fail(cfg):
    payload = copy.deepcopy(PAYLOAD)
    del payload["hourly"]["snowfall"]
    with pytest.raises(ValueError, match="expected"):
        src.to_frame(payload, cfg, INGESTED)


def test_a_payload_not_in_utc_fails(cfg):
    # What Open-Meteo returns for timezone=Europe/Kyiv: the same columns, one fixed offset (GMT+2).
    payload = copy.deepcopy(PAYLOAD) | {"utc_offset_seconds": 7200, "timezone": "Europe/Kyiv"}
    with pytest.raises(ValueError, match="not UTC"):
        src.to_frame(payload, cfg, INGESTED)


def test_last_available_day(cfg):
    assert src.last_available_day(cfg, date(2026, 12, 4)) == date(2026, 11, 29)  # lag_days = 5


@respx.mock
def test_backfill_writes_one_file_per_year_and_is_idempotent(cfg, monkeypatch):
    monkeypatch.setattr(src.time, "sleep", lambda s: None)
    route = respx.get(cfg["sources"][src.NAME]["url"]).mock(
        return_value=httpx.Response(200, json=PAYLOAD, headers={"X-RateLimit-Cost": "28.8"})
    )
    for _ in range(2):  # a second run must not add rows
        src.backfill(cfg, 2023, 2024)

    assert route.call_count == 4
    params = route.calls.last.request.url.params
    assert (params["models"], params["timezone"]) == ("era5", "GMT")
    assert params["start_date"] == "2024-01-01" and params["end_date"] == "2024-12-31"
    for year in (2023, 2024):
        assert read_partition(cfg["storage"]["raw_root"], src.NAME, year).height == 48


def payload_for(first: date, last: date, temperature: float = 1.0) -> dict:
    """A payload shaped like the real fixture, with one row per hour of [first, last] and one value everywhere."""
    hours = int((last - first).days + 1) * 24
    times = [
        (datetime.combine(first, datetime.min.time()) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M")
        for h in range(hours)
    ]
    payload = copy.deepcopy(PAYLOAD)
    payload["hourly"] = {"time": times} | {name: [temperature] * hours for name in PAYLOAD["hourly"] if name != "time"}
    return payload


def mock_archive(cfg, payload):
    return respx.get(cfg["sources"][src.NAME]["url"]).mock(
        return_value=httpx.Response(200, json=payload, headers={"X-RateLimit-Cost": "1.1"})
    )


@respx.mock
def test_refresh_window_and_idempotency(cfg):
    # today 2026-12-04, lag 5 -> last day 2026-11-29; 30 days -> 2026-10-31..2026-11-29
    route = mock_archive(cfg, payload_for(date(2026, 10, 31), date(2026, 11, 29)))
    for _ in range(2):
        paths = src.refresh(cfg, date(2026, 12, 4))

    params = route.calls.last.request.url.params
    assert (params["start_date"], params["end_date"]) == ("2026-10-31", "2026-11-29")
    assert [p.parent.name for p in paths] == ["year=2026"]
    assert read_partition(cfg["storage"]["raw_root"], src.NAME, 2026).height == 30 * 24


@respx.mock
def test_refresh_keeps_older_rows_and_replaces_the_window(cfg):
    raw_root = cfg["storage"]["raw_root"]
    # The stored file, as a backfill left it: 1 Oct..29 Nov, temperature 1.0 everywhere.
    old = src.to_frame(payload_for(date(2026, 10, 1), date(2026, 11, 29), temperature=1.0), cfg, INGESTED)
    write_partition(old, raw_root, src.NAME, 2026)

    # The source now has new values (2.0) for the refresh window.
    mock_archive(cfg, payload_for(date(2026, 10, 31), date(2026, 11, 29), temperature=2.0))
    src.refresh(cfg, date(2026, 12, 4))

    df = read_partition(raw_root, src.NAME, 2026)
    assert df.height == old.height  # same hours, nothing added or lost
    before = df.filter(pl.col("time") < datetime(2026, 10, 31, tzinfo=UTC))
    inside = df.filter(pl.col("time") >= datetime(2026, 10, 31, tzinfo=UTC))
    assert before["temperature_2m"].unique().to_list() == [1.0]  # outside the window: kept
    assert inside["temperature_2m"].unique().to_list() == [2.0]  # inside: the source's new values


@respx.mock
def test_refresh_in_january_rewrites_two_year_files(cfg):
    # today 2026-01-10 -> last day 2026-01-05; window 2025-12-07..2026-01-05
    mock_archive(cfg, payload_for(date(2025, 12, 7), date(2026, 1, 5)))
    paths = src.refresh(cfg, date(2026, 1, 10))

    assert [p.parent.name for p in paths] == ["year=2025", "year=2026"]
    raw_root = cfg["storage"]["raw_root"]
    assert read_partition(raw_root, src.NAME, 2025).height == 25 * 24  # 7..31 December
    assert read_partition(raw_root, src.NAME, 2026).height == 5 * 24  # 1..5 January
