import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from mriaka.export import DAYS_AHEAD, export_daily, kyiv_today, read_warnings

LOCATION = {"name": "Kyiv", "timezone": "Europe/Kyiv"}


@pytest.fixture
def cfg(tmp_path):
    """A tiny DuckDB file with the two relations export.py reads: 20 days of mart_daily and one forecast."""
    database = tmp_path / "mriaka.duckdb"
    with duckdb.connect(database) as con:
        con.execute("set TimeZone = 'UTC'")
        con.execute("""
            create table mart_daily as
            select cast(date '2026-11-28' + to_days(cast(i as integer)) as date) as kyiv_date,
                   case when i < 2 then 'observed' else 'forecast' end as kind,
                   -1.25 - i as temperature_min_c, 2.04 + i as temperature_max_c, 0.06 * i as precipitation_mm,
                   case when i < 2 then 1 else 7 end as sources,
                   case when i < 2 then 'era5' else 'ecmwf_ifs025,gfs_seamless' end as source_names
            from range(20) as t(i)
        """)
        con.execute("""
            create table stg_open_meteo_forecast as
            select timestamptz '2026-12-04 09:17:03+00' as ingested_at
            union all select timestamptz '2026-12-04 08:17:00+00'
        """)
    return {
        "location": LOCATION,
        "storage": {
            "database": str(database),
            "site_root": str(tmp_path / "site"),
            "freshness": str(tmp_path / "sources.json"),  # missing: no warnings
        },
        "sources": SOURCES,
    }


SOURCES = {
    "open_meteo_forecast": {"title": "Open-Meteo Forecast"},
    "open_meteo_archive": {"title": "Open-Meteo Archive"},
}


def freshness_result(name, status, max_loaded_at=None):
    """One result of dbt/target/sources.json, with only the fields export.py reads."""
    result = {"unique_id": f"source.mriaka.raw.{name}", "status": status}
    if max_loaded_at is not None:
        result["max_loaded_at"] = max_loaded_at
    return result


def write_freshness(path, *results):
    path.write_text(json.dumps({"metadata": {}, "results": list(results)}))


def test_kyiv_today_after_kyiv_midnight():
    # 22:30 UTC = 00:30 the next day in Kyiv (UTC+2 in winter, UTC+3 in summer).
    assert kyiv_today(datetime(2026, 12, 4, 22, 30, tzinfo=UTC), "Europe/Kyiv") == date(2026, 12, 5)
    assert kyiv_today(datetime(2026, 7, 4, 21, 30, tzinfo=UTC), "Europe/Kyiv") == date(2026, 7, 5)
    assert kyiv_today(datetime(2026, 12, 4, 21, 30, tzinfo=UTC), "Europe/Kyiv") == date(2026, 12, 4)


def test_export_writes_today_and_the_next_7_days(cfg):
    path = export_daily(cfg, now=datetime(2026, 12, 4, 22, 30, tzinfo=UTC))
    data = json.loads(path.read_text())

    assert path.name == "daily.json"
    assert data["location"] == "Kyiv"
    assert data["updated_at"] == "2026-12-04T09:17:03Z"  # the newest forecast download
    dates = [d["date"] for d in data["days"]]
    first = date(2026, 12, 5)  # Kyiv today, not the UTC date
    assert dates == [(first + timedelta(days=i)).isoformat() for i in range(DAYS_AHEAD + 1)]
    assert data["warnings"] == []


def test_export_rounds_and_splits_the_model_names(cfg):
    data = json.loads(export_daily(cfg, now=datetime(2026, 12, 4, 9, 0, tzinfo=UTC)).read_text())
    day = data["days"][0]  # 2026-12-04 = i 6

    assert day == {
        "date": "2026-12-04",
        "kind": "forecast",
        "temperature_min_c": -7.2,
        "temperature_max_c": 8.0,
        "precipitation_mm": 0.4,
        "sources": 7,
        "source_names": ["ecmwf_ifs025", "gfs_seamless"],
    }


def test_export_fails_without_a_row_for_today(cfg):
    with pytest.raises(ValueError, match="no row for today"):
        export_daily(cfg, now=datetime(2027, 1, 1, 12, 0, tzinfo=UTC))


def test_export_fails_without_a_forecast(cfg):
    with duckdb.connect(cfg["storage"]["database"]) as con:
        con.execute("delete from stg_open_meteo_forecast")
    with pytest.raises(ValueError, match="no forecast"):
        export_daily(cfg, now=datetime(2026, 12, 4, 9, 0, tzinfo=UTC))


def test_warnings_only_for_sources_that_did_not_pass(tmp_path):
    path = tmp_path / "sources.json"
    write_freshness(
        path,
        freshness_result("open_meteo_forecast", "warn", "2026-12-04T09:19:48.660435+00:00"),
        freshness_result("open_meteo_archive", "pass", "2026-12-04T06:17:00+00:00"),
        freshness_result("open_meteo_current", "runtime error"),  # dbt could not read it; no title in SOURCES
    )

    assert read_warnings(path, SOURCES) == [
        {"source": "Open-Meteo Forecast", "since": "2026-12-04T09:19:48Z"},
        {"source": "open_meteo_current", "since": None},
    ]


def test_no_freshness_file_means_no_warnings(tmp_path, capsys):
    assert read_warnings(tmp_path / "missing.json", SOURCES) == []
    assert "dbt source freshness" in capsys.readouterr().err


def test_export_writes_the_warnings(cfg):
    write_freshness(
        Path(cfg["storage"]["freshness"]), freshness_result("open_meteo_archive", "warn", "2026-12-03T06:17:00+00:00")
    )
    data = json.loads(export_daily(cfg, now=datetime(2026, 12, 4, 9, 0, tzinfo=UTC)).read_text())

    assert data["warnings"] == [{"source": "Open-Meteo Archive", "since": "2026-12-03T06:17:00Z"}]
