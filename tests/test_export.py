import json
from datetime import UTC, date, datetime, timedelta

import duckdb
import pytest

from mriaka.export import DAYS_AHEAD, export_daily, kyiv_today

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
                   case when i < 2 then 'archive' else 'forecast' end as kind,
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
    return {"location": LOCATION, "storage": {"database": str(database), "site_root": str(tmp_path / "site")}}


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
