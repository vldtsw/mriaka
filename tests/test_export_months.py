import json
from datetime import UTC, datetime

import duckdb
import pytest

from mriaka.export_months import (
    export_months,
)

LOCATION = {"name": "Kyiv", "timezone": "Europe/Kyiv", "latitude": 50.45, "longitude": 30.52}
SOURCES = {
    "open_meteo_seasonal_ec46": {"title": "Open-Meteo Seasonal EC46"},
    "open_meteo_forecast": {"title": "Open-Meteo Forecast"},
}
NOW = datetime(2026, 12, 4, 12, 20, tzinfo=UTC)


@pytest.fixture
def cfg(tmp_path):
    """A tiny DuckDB file with the relations export_months.py reads: 21 outlook days from 3 Dec (UTC) whose models
    drop from 3 to 1, three weeks and two SEAS5 months."""
    database = tmp_path / "mriaka.duckdb"
    with duckdb.connect(database) as con:
        con.execute("set TimeZone = 'UTC'")
        con.execute("""
            create table mart_extended as
            select cast(date '2026-12-03' + to_days(cast(i as integer)) as date) as utc_date,
                   case when i < 14 then 3 when i < 17 then 2 else 1 end as sources,
                   case when i < 14 then 'ecmwf_ec46,gem_global_ensemble,ncep_gefs05'
                        when i < 17 then 'ecmwf_ec46,gem_global_ensemble' else 'ecmwf_ec46' end as source_names,
                   -6.04 + i / 10 as temperature_min_c, -12.0 - i as temperature_min_c_low,
                   0.46 + i / 10 as temperature_max_c, 3.0 + i as temperature_max_c_high,
                   -2.0 as normal_temperature_min_c, 1.0 as normal_temperature_max_c,
                   -4.04 + i / 10 as anomaly_temperature_min_c, -0.54 + i / 10 as anomaly_temperature_max_c
            from range(21) as t(i)
        """)
        con.execute("""
            create table mart_extended_weekly as
            select * from (values
                (1, date '2026-12-03', date '2026-12-09', 3, -6.04, -0.96, -1.2, -0.6, 8.34, 10.5),
                (2, date '2026-12-10', date '2026-12-16', 3, -4.0, 1.0, 0.2, 0.1, 12.5, 10.4),
                (3, date '2026-12-17', date '2026-12-23', 1, -11.0, -2.0, 1.0, 0.6, 4.0, 9.6)
            ) as t(week, week_start, week_end, sources_min, temperature_min_c, temperature_max_c,
                   anomaly_temperature_min_c, anomaly_temperature_max_c, precipitation_mm, normal_precipitation_mm)
        """)
        con.execute("""
            create table mart_seasonal as
            select * from (values
                (date '2026-11-01', 'ecmwf_seas5_ensemble_mean', 0.4, 1.0),
                (date '2026-12-01', 'ecmwf_seas5_ensemble_mean', 1.3, 4.5),
                (date '2027-01-01', 'ecmwf_seas5_ensemble_mean', -0.7, -2.3)
            ) as t(month_start, model, temperature_anomaly_k, precipitation_anomaly_mm),
            (select timestamptz '2026-12-04 12:03:05+00' as ingested_at)
        """)
        con.execute(
            "create table stg_open_meteo_ensemble as select timestamptz '2026-12-04 12:03:05+00' as ingested_at"
        )
        con.execute(
            "create table stg_open_meteo_seasonal_ec46 as select timestamptz '2026-12-04 12:03:11+00' as ingested_at"
        )
    return {
        "location": LOCATION,
        "storage": {
            "database": str(database),
            "site_root": str(tmp_path / "site"),
            "freshness": str(tmp_path / "sources.json"),
        },
        "sources": SOURCES,
    }


def export(cfg):
    paths = export_months(cfg, NOW)
    return paths, json.loads(paths[0].read_text())


def test_export_writes_the_page_and_its_charts(cfg):
    paths, data = export(cfg)

    assert [p.name for p in paths] == ["months.json", "months-outlook.json"]
    assert data["updated_at"] == "2026-12-04T12:03:11Z"  # the newest ensemble download, not the hourly forecast
    assert data["today"] == "2026-12-04"


def test_a_week_has_its_forecast_and_its_normal_on_one_scale_of_all_weeks(cfg):
    _, data = export(cfg)
    first = data["weeks"][0]
    # The normal = the forecast minus the mart's difference, low and high apart: −6.04 + 1.2, −0.96 + 0.6.
    assert (first["normal_temperature_min_c"], first["normal_temperature_max_c"]) == (-4.8, -0.4)
    # The scale takes the normals in: from week 3's normal low (−12.0, below its forecast −11.0) to week 2's high 1.0.
    assert (first["temperature_min_c"], first["temperature_max_c"]) == (-6.0, -1.0)
    assert (first["temperature_bar"]["left"], first["temperature_bar"]["width"]) == (45.8, 39.1)
    assert (first["normal_bar"]["left"], first["normal_bar"]["width"]) == (55.1, 34.5)
    assert data["weeks_two_digit_temperatures"] is True  # "−11°" needs the wider columns
