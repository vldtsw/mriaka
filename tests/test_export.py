import json
from datetime import UTC, date, datetime, timedelta

import duckdb
import pytest

from mriaka.export import (
    DAYS_AHEAD,
    export_daily,
    export_now,
    kyiv_today,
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
                   -1.25 - i as temperature_min_c, -3.04 - i as temperature_min_c_low, -0.46 - i as temperature_min_c_high,
                   2.04 + i as temperature_max_c, 1.0 + i as temperature_max_c_low, 3.96 + i as temperature_max_c_high,
                   0.06 * i as precipitation_mm,
                   case when i < 2 then 1 else 7 end as precipitation_sources,
                   case when i < 2 then 0 else 2 end as wet_sources,
                   3.34 as wind_speed_ms,
                   73 as weather_code,
                   case when i < 2 then 1 else 7 end as sources,
                   case when i < 2 then 1 else 7 end as temperature_sources,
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
                   4.04 as wind_speed_ms, 319.4 as wind_direction_deg, 3 as weather_code, 2 as sources,
                   timestamptz '2026-12-04 09:37:05.48+00' as ingested_at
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


@pytest.mark.parametrize(
    ("current_ingested_at", "updated_at"),
    [
        # The :37 run downloaded only the current weather: "updated" moves with it, not with the forecast (09:17).
        ("2026-12-04 09:37:05.48+00", "2026-12-04T09:37:05Z"),
        # The current weather failed at :37 and is older than the forecast: the forecast time.
        ("2026-12-04 08:57:00+00", "2026-12-04T09:17:03Z"),
    ],
)
def test_now_updated_is_the_newest_download_on_the_page(cfg, current_ingested_at, updated_at):
    with duckdb.connect(cfg["storage"]["database"]) as con:
        con.execute("update mart_now set ingested_at = ?::timestamptz", [current_ingested_at])
    path = export_now(cfg, now=datetime(2026, 12, 4, 9, 40, tzinfo=UTC))
    assert json.loads(path.read_text())["updated_at"] == updated_at
