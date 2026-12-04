import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import polars as pl
import pytest

from mriaka.export import (
    DAYS_AHEAD,
    HOURLY_SCHEMA,
    export_daily,
    export_now,
    kyiv_today,
    next_wet_hour,
    read_warnings,
    wet_amount,
)

LOCATION = {"name": "Kyiv", "timezone": "Europe/Kyiv", "latitude": 50.45, "longitude": 30.52}


@pytest.fixture
def cfg(tmp_path):
    """A tiny DuckDB file with the relations export.py reads: 20 days of mart_daily, 48 hours of mart_hourly,
    one row of mart_now and the forecast download times."""
    database = tmp_path / "mriaka.duckdb"
    with duckdb.connect(database) as con:
        con.execute("set TimeZone = 'UTC'")
        con.execute("""
            create table mart_daily as
            select cast(date '2026-11-28' + to_days(cast(i as integer)) as date) as kyiv_date,
                   case when i < 2 then 'observed' else 'forecast' end as kind,
                   -1.25 - i as temperature_min_c, 2.04 + i as temperature_max_c, 0.06 * i as precipitation_mm,
                   73 as weather_code,
                   case when i < 2 then 1 else 7 end as sources,
                   case when i < 2 then 'era5' else 'ecmwf_ifs025,gfs_seamless' end as source_names
            from range(20) as t(i)
        """)
        con.execute("""
            create table stg_open_meteo_forecast as
            select timestamptz '2026-12-04 09:17:03+00' as ingested_at
            union all select timestamptz '2026-12-04 08:17:00+00'
        """)
        # From 2026-12-04 00:00 UTC: snow (0.5 mm) only at 16:00 UTC; 0.05 mm at 11:00 UTC is below a wet hour.
        con.execute("""
            create table mart_hourly as
            select timestamptz '2026-12-04 00:00+00' + to_hours(cast(i as integer)) as time_utc,
                   timestamp '2026-12-04 02:00' + to_hours(cast(i as integer)) as time_kyiv,
                   -2.04 - i / 10 as temperature_c,
                   case i when 16 then 0.5 when 11 then 0.05 else 0.0 end as precipitation_mm,
                   case i when 16 then 71 else 3 end as weather_code
            from range(48) as t(i)
        """)
        con.execute("""
            create table mart_now as
            select timestamptz '2026-12-04 09:15+00' as time_utc, true as is_day, -3.24 as temperature_c,
                   -7.38 as apparent_temperature_c, 87.4 as relative_humidity_pct, -5.06 as dew_point_c,
                   1028.3 as pressure_msl_hpa, -1.42 as pressure_change_3h_hpa, 100.0 as cloud_cover_pct,
                   4.04 as wind_speed_ms, 319.4 as wind_direction_deg, 3 as weather_code, 2 as sources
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
        "weather_code": 73,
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


def test_export_now_writes_the_now_page(cfg):
    data = json.loads(export_now(cfg, now=datetime(2026, 12, 4, 9, 20, tzinfo=UTC)).read_text())

    assert data["now"]["temperature_c"] == -3.2
    assert data["now"]["wind_direction_deg"] == 319.0 and data["now"]["relative_humidity_pct"] == 87.0
    assert [h["time"][11:16] for h in data["hours"]] == ["10:00", "11:00", "12:00", "13:00", "14:00", "15:00"]
    assert [h["is_day"] for h in data["hours"]] == [True, True, True, True, False, False]  # sunset 13:55 UTC
    assert data["hours"][1]["precipitation_mm"] == 0.0  # 0.05 mm: not a wet hour
    assert data["today"]["next_wet_hour"] == {"time": "2026-12-04T16:00:00Z", "now": False, "weather_code": 71}
    assert data["tomorrow"]["date"] == "2026-12-05"
    assert f"{data['sun']['sunrise'][11:16]}" == "05:40"


def test_export_now_fails_without_the_current_weather(cfg):
    with duckdb.connect(cfg["storage"]["database"]) as con:
        con.execute("delete from mart_now")
    with pytest.raises(ValueError, match="mart_now has 0 rows"):
        export_now(cfg, now=datetime(2026, 12, 4, 9, 20, tzinfo=UTC))


def test_export_now_fails_when_the_forecast_is_old(cfg):
    with pytest.raises(ValueError, match="no forecast from 2026-12-06 00:00"):
        export_now(cfg, now=datetime(2026, 12, 6, 0, 5, tzinfo=UTC))


def hours_frame(rows):
    return pl.DataFrame(rows, schema=HOURLY_SCHEMA, orient="row")


def test_next_wet_hour_now_and_only_today():
    t = datetime(2026, 12, 4, 21, 0, tzinfo=UTC)  # 23:00 in Kyiv
    hours = hours_frame(
        [
            (t, datetime(2026, 12, 4, 23, 0), 0.0, 0.3, 61),
            (t + timedelta(hours=1), datetime(2026, 12, 5, 0, 0), 0.0, 2.0, 71),  # tomorrow in Kyiv
        ]
    )
    assert next_wet_hour(hours, date(2026, 12, 4)) == {"time": "2026-12-04T21:00:00Z", "now": True, "weather_code": 61}
    assert next_wet_hour(hours.slice(1), date(2026, 12, 4)) is None  # the wet hour is already 5 Dec in Kyiv


def test_wet_amount_hides_what_rounds_to_a_trace():
    assert wet_amount(0.05) == 0.0
    assert wet_amount(0.1) == 0.1
    assert wet_amount(None) is None
