import json
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from mriaka.build import PAGES, render, site_context
from mriaka.charts import COLOURS
from mriaka.config import load_config
from mriaka.export_history import (
    ANOMALY_CHART,
    CHART_DAYS,
    SHOWN_DAYS,
    anomaly_sentence,
    export_history,
    signed_text,
)

CONFIG = Path(__file__).resolve().parents[1] / "config.toml"
LOCATION = {"name": "Kyiv", "timezone": "Europe/Kyiv", "latitude": 50.45, "longitude": 30.52}
MISSING_DAY = date(2026, 6, 15)


@pytest.fixture
def cfg(tmp_path):
    """A tiny DuckDB file with the relations export_history.py reads.

    mart_history_daily: 2025-11-01 … 2026-12-01 without MISSING_DAY. The mean anomaly is +1.5° (min +1, max +2),
    and −2.0° (min −3, max −1) on the last 7 days. 3 sources, 2 on 29-30 Nov and 1 on 1 Dec (the archives come
    late); two old rows give the first year of the station (1881) and of ERA5 (1940).
    mart_on_this_day: 1 Dec, 4 Dec and 29 Feb.
    """
    database = tmp_path / "mriaka.duckdb"
    with duckdb.connect(database) as con:
        con.execute("set TimeZone = 'UTC'")
        con.execute("""
            create table mart_history_daily as
            with days as (
                select cast(range as date) as kyiv_date
                from range(date '2025-11-01', date '2026-12-02', interval 1 day)
            )
            select kyiv_date,
                   case when kyiv_date = date '2026-12-01' then 1
                        when kyiv_date >= date '2026-11-29' then 2 else 3 end as sources,
                   case when kyiv_date = date '2026-12-01' then 'nasa_power'
                        when kyiv_date >= date '2026-11-29' then 'nasa_power,station_33345'
                        else 'era5,nasa_power,station_33345' end as source_names,
                   case when kyiv_date >= date '2026-11-25' then -3.0 else 1.0 end as anomaly_temperature_min_c,
                   case when kyiv_date >= date '2026-11-25' then -1.0 else 2.0 end as anomaly_temperature_max_c
            from days
            where kyiv_date <> date '2026-06-15'
            union all select date '1881-01-01', 1, 'station_33345', 0.5, 0.5
            union all select date '1940-01-02', 2, 'era5,station_33345', 0.5, 0.5
        """)
        con.execute("""
            create table mart_on_this_day as
            select * from (values
                (12, 4, 12.04, 2008, -18.44, 1998, 15.06, 1886, 1881, 140, -3.84, 0.55, 1.47),
                (12, 1, 13.0, 1898, -20.6, 1998, 31.7, 1973, 1881, 141, -3.55, 1.01, 1.54),
                (2, 29, 12.1, 2024, -17.9, 1952, 8.2, 1924, 1884, 34, -4.1, 2.32, 1.51)
            ) as t(month, day, record_high_c, record_high_year, record_low_c, record_low_year,
                   record_precipitation_mm, record_precipitation_year, first_year, years,
                   normal_temperature_min_c, normal_temperature_max_c, normal_precipitation_mm)
        """)
        con.execute(
            "create table stg_open_meteo_forecast as select timestamptz '2026-12-04 09:17:03+00' as ingested_at"
        )
    return {
        "location": LOCATION,
        "storage": {
            "database": str(database),
            "site_root": str(tmp_path / "site"),
            "freshness": str(tmp_path / "sources.json"),  # missing: no warnings
        },
        "sources": {},
    }


def export(cfg, now):
    history_path, chart_path = export_history(cfg, now)
    return json.loads(history_path.read_text()), json.loads(chart_path.read_text())


def test_on_this_day_is_the_kyiv_calendar_day(cfg):
    # 22:30 UTC on 3 Dec = 00:30 on 4 Dec in Kyiv.
    data, _ = export(cfg, datetime(2026, 12, 3, 22, 30, tzinfo=UTC))
    day = data["on_this_day"]

    assert data["today"] == "2026-12-04"
    assert day["title"] == "4 December" and day["leap_day"] is False
    assert day["record_high"] == {"value_c": 12.0, "year": 2008}
    assert day["record_low"] == {"value_c": -18.4, "year": 1998}
    assert day["wettest"] == {"value_mm": 15.1, "year": 1886}
    assert (day["normal_min_c"], day["normal_max_c"], day["normal_precipitation_mm"]) == (-3.8, 0.6, 1.5)
    assert (day["first_year"], day["years"]) == (1881, 140)
    assert data["updated_at"] == "2026-12-04T09:17:03Z"


def test_29_february_has_its_own_records(cfg):
    data, _ = export(cfg, datetime(2028, 2, 29, 10, 0, tzinfo=UTC))
    day = data["on_this_day"]

    assert day["title"] == "29 February" and day["leap_day"] is True
    assert (day["first_year"], day["years"], day["record_low"]["year"]) == (1884, 34, 1952)


def test_a_calendar_day_without_records_fails(cfg):
    with pytest.raises(ValueError, match="0 rows for 05 December"):
        export_history(cfg, datetime(2026, 12, 5, 10, 0, tzinfo=UTC))


def test_the_anomalies_end_on_the_newest_observed_day(cfg):
    data, _ = export(cfg, datetime(2026, 12, 4, 12, 20, tzinfo=UTC))
    anomaly = data["anomaly"]

    assert (anomaly["newest_date"], anomaly["newest_title"]) == ("2026-12-01", "Tue 1 Dec")
    # 7 days: all −2.0. 30 days: 23 × 1.5 and 7 × −2.0 = 0.68. 365 days: one day missing, 357 × 1.5 and 7 × −2.0.
    assert [(p["days"], p["anomaly_c"], p["text"], p["warmer"]) for p in anomaly["periods"]] == [
        (7, -2.0, "−2.0°", False),
        (30, 0.7, "+0.7°", True),
        (365, 1.4, "+1.4°", True),
    ]
    assert anomaly["summary"] == "The last 30 days were 0.7° warmer than normal."


def test_today_is_never_the_newest_observed_day(cfg):
    data, _ = export(cfg, datetime(2026, 12, 1, 10, 0, tzinfo=UTC))

    assert data["anomaly"]["newest_date"] == "2026-11-30"  # 1 Dec is today: not a whole observed day yet


def test_the_page_counts_the_sources(cfg):
    data, _ = export(cfg, datetime(2026, 12, 4, 12, 20, tzinfo=UTC))

    assert data["anomaly"]["sources_per_day"] == [
        {"sources": 3, "days": 361},
        {"sources": 2, "days": 2},
        {"sources": 1, "days": 1},
    ]
    assert data["anomaly"]["newest_has_fewer_sources"] is True
    assert data["sources"] == [
        {"name": "the Kyiv weather station", "since": 1881},
        {"name": "ERA5", "since": 1940},
        {"name": "NASA POWER", "since": 2025},
    ]


def test_the_anomaly_chart_has_one_bar_per_day(cfg):
    _, option = export(cfg, datetime(2026, 12, 4, 12, 20, tzinfo=UTC))
    labels, bars = option["xAxis"]["data"], option["series"][0]["data"]

    assert len(labels) == len(bars) == CHART_DAYS
    assert (labels[0], labels[-1]) == ("2 Dec", "1 Dec")
    assert bars[labels.index("15 Jun")] is None  # a missing day is a gap, not 0
    assert bars[0] == 1.5  # warm: the series colour
    assert bars[-1] == {"value": -2.0, "itemStyle": {"color": COLOURS["cold"]}}
    assert option["series"][0]["itemStyle"]["color"] == COLOURS["warm"]
    assert option["dataZoom"][0]["startValue"] == CHART_DAYS - SHOWN_DAYS  # opens on the last 90 days
    assert option["xAxis"]["axisLine"]["onZero"] is False
    assert "scale" not in option["yAxis"]  # bars start at 0


def test_signed_text_and_the_sentence():
    assert signed_text(1.44) == "+1.4°"
    assert signed_text(-2.36) == "−2.4°"  # a real minus sign
    assert signed_text(-0.04) == "0.0°"
    assert anomaly_sentence(-1.44, 30) == "The last 30 days were 1.4° colder than normal."
    assert anomaly_sentence(0.04, 30) == "The last 30 days were as warm as normal."


def history_page():
    return next(p for p in PAGES if p.file == "history.html")


def test_the_history_page_shows_the_records_and_the_anomalies(cfg):
    data, _ = export(cfg, datetime(2026, 12, 4, 12, 20, tzinfo=UTC))
    html = render(history_page(), site_context(load_config(CONFIG)), {"history": data})

    assert 'On this day · <time datetime="2026-12-04">4 December</time>' in html
    assert "−18°" in html and "in 1998" in html and "15.1 mm" in html
    assert "Records since 1881 (140 years with data)." in html
    assert "The last 30 days were 0.7° warmer than normal." in html
    assert f'data-chart="data/charts/{ANOMALY_CHART}.json"' in html
    assert "3 sources on 361 days, 2 sources on 2 days, 1 source on 1 day." in html
    assert "the Kyiv weather station since 1881, ERA5 since 1940, NASA POWER since 2025." in html
    assert "1991–2020" in html


def test_the_history_page_on_29_february(cfg):
    data, _ = export(cfg, datetime(2028, 2, 29, 10, 0, tzinfo=UTC))
    html = render(history_page(), site_context(load_config(CONFIG)), {"history": data})

    assert "29 February comes once in four years, so its records have only 34 years (since 1884)." in html
