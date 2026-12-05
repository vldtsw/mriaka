import json
from datetime import UTC, datetime

import duckdb
import polars as pl
import pytest

from mriaka.charts import COLOURS
from mriaka.export_cgo import STRIPE_COLOURS, stripe_colour, warmest_years
from mriaka.export_history import (
    export_history,
    place_json,
    scale_part,
    trend,
    trend_labels,
    trend_summary,
)

LOCATION = {"name": "Kyiv", "timezone": "Europe/Kyiv", "latitude": 50.45, "longitude": 30.52}


@pytest.fixture
def cfg(tmp_path):
    """A tiny DuckDB file with the relations export_history.py reads.

    mart_history_daily: 2025-11-01 … 2026-12-01 without 2026-06-15. The mean anomaly is +1.5° (min +1, max +2),
    and −2.0° (min −3, max −1) on the last 7 days.
    mart_on_this_day: 1 Dec, 4 Dec and 29 Feb.
    mart_station_daily: 4 Dec of 1998 (the record low), 2000 (no temperature), 2008 (the record high), 2023 and
    2024 (the min only).
    mart_cgo_monthly: 14 months from Oct 2025, the newest without a mean yet; anomalies −2° … +10°.
    mart_cgo_yearly: 1881–2025 with only five years, so 1883 and 1885–2023 are gaps.
    mart_daily: today's forecast for 4 Dec only (−1° … 2°).
    mart_this_day_by_year: 4 Dec on one exact line, 1 °C warmer each year (1881 −3°, 1882 −2°, 1884 0°; 1883 is a
    gap), and rows that must not count: 2026 (this year) and 5 Dec.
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
                   case when kyiv_date >= date '2026-11-25' then -3.0 else 1.0 end as anomaly_temperature_min_c,
                   case when kyiv_date >= date '2026-11-25' then -1.0 else 2.0 end as anomaly_temperature_max_c
            from days
            where kyiv_date <> date '2026-06-15'
        """)
        con.execute("""
            create table mart_on_this_day as
            select * from (values
                (12, 4, 12.04, 2008, -18.44, 1998, 15.06, 1886, 1881, 2023, 140, -3.84, 0.55, 1.47),
                (12, 1, 13.0, 1898, -20.6, 1998, 31.7, 1973, 1881, 2025, 141, -3.55, 1.01, 1.54),
                (2, 29, 12.1, 2024, -17.9, 1952, 8.2, 1924, 1884, 2024, 34, -4.1, 2.32, 1.51)
            ) as t(month, day, record_high_c, record_high_year, record_low_c, record_low_year,
                   record_precipitation_mm, record_precipitation_year, first_year, last_year, years,
                   normal_temperature_min_c, normal_temperature_max_c, normal_precipitation_mm)
        """)
        con.execute("""
            create table mart_station_daily as
            select kyiv_date, make_date(2000, month(kyiv_date), day(kyiv_date)) as calendar_day,
                   year(kyiv_date) as year, temperature_min_c::double as temperature_min_c,
                   temperature_max_c::double as temperature_max_c
            from (values
                (date '1998-12-04', -18.44, -9.0),
                (date '2000-12-04', null, null),
                (date '2008-12-04', 5.0, 12.04),
                (date '2023-12-04', -2.0, 1.0),
                (date '2023-12-05', -30.0, 30.0),
                (date '2024-12-04', -3.9, null)
            ) as t(kyiv_date, temperature_min_c, temperature_max_c)
        """)
        con.execute("""
            create table mart_cgo_monthly as
            select cast(date '2025-10-01' + to_months(cast(i as integer)) as date) as month_start,
                   case when i = 13 then null else -1.0 + i end as temperature_mean_c,
                   1.0 as normal_temperature_mean_c,
                   case when i = 13 then null else -2.0 + i end as anomaly_temperature_mean_c
            from range(14) as t(i)
        """)
        con.execute("""
            create table mart_cgo_yearly as
            select * from (values (1881, -3.4), (1882, -1.0), (1884, 0.3), (2024, 2.4), (2025, 1.4))
                as t(year, anomaly_temperature_mean_c)
        """)
        con.execute("""
            create table mart_daily as
            select date '2026-12-04' as kyiv_date, 'forecast' as kind, -1.0::double as temperature_min_c,
                   2.0::double as temperature_max_c
        """)
        con.execute("""
            create table mart_this_day_by_year as
            select month, day, year, temperature_mean_c::double as temperature_mean_c
            from (values (12, 4, 1881, -3.0), (12, 4, 1882, -2.0), (12, 4, 1884, 0.0), (12, 4, 2026, 99.0),
                         (12, 5, 1883, 99.0))
                as t(month, day, year, temperature_mean_c)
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
        "providers": {"cgo": {"home": "https://cgo-sreznevskyi.kyiv.ua/"}},
    }


def export(cfg, now):
    history_path, chart_path, *_ = export_history(cfg, now)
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
    assert (day["first_year"], day["last_year"], day["years"]) == (1881, 2023, 140)
    assert data["updated_at"] == "2026-12-04T09:17:03Z"


def test_the_normal_and_today_on_the_scale_of_the_records(cfg):
    day = export(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))[0]["on_this_day"]

    # Record low −18.44 = 0 %, record high 12.04 = 100 %: the normal −3.84 … 0.55, today −1 … 2.
    assert (day["today_min_c"], day["today_max_c"]) == (-1.0, 2.0)
    assert day["scale"] == {"normal": {"left": 47.9, "width": 14.4}, "today": {"left": 57.2, "width": 9.8}}


def test_without_a_forecast_for_today_the_scale_has_no_today(cfg):
    day = export(cfg, datetime(2026, 12, 1, 12, 0, tzinfo=UTC))[0]["on_this_day"]

    assert day["today_min_c"] is None and day["scale"]["today"] is None
    assert day["scale"]["normal"] is not None


def test_a_value_beyond_a_record_stays_at_the_end_of_the_scale():
    assert scale_part(-25.0, -15.0, -20.0, 10.0) == {"left": 0.0, "width": 16.7}
    assert scale_part(5.0, 14.0, -20.0, 10.0) == {"left": 83.3, "width": 16.7}
    assert scale_part(None, 1.0, -20.0, 10.0) is None


def test_the_last_12_months_of_the_station(cfg):
    paths = export_history(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))
    data = json.loads(paths[0].read_text())

    assert [p.name for p in paths] == [
        "history.json",
        "history-anomaly.json",
        "history-this-day.json",
        "history-months.json",
        "history-stripes.json",
        "history-day-trend.json",
    ]
    months = data["cgo"]["months"]
    # The newest month without a mean is skipped: Oct 2025 is too old, Nov 2025 … Oct 2026 are the 12.
    assert [m["label"] for m in (months[0], months[-1])] == ["Nov 2025", "Oct 2026"]
    assert data["cgo"]["summary"] == (
        "10 warmer than normal, 1 colder, 1 near normal. Warmest: Oct 2026 (+10.0°); coldest: Nov 2025 (−1.0°)."
    )
    first = months[0]
    assert (first["mean_text"], first["difference_text"], first["temperature_class"]) == ("0.0°", "−1.0°", "text-cold")
    chart = json.loads(paths[3].read_text())
    assert chart["xAxis"]["data"][:3] == ["Nov\n2025", "Dec", "Jan\n2026"]
    # Every bar shows its number: above a warm bar, below a cold one (Nov 2025, −1.0°).
    bars = chart["series"][0]
    assert bars["label"]["formatter"] == "{c}°"
    assert bars["data"][0]["label"] == {"position": "bottom"} and "label" not in bars["data"][1]


def test_the_warming_stripes(cfg):
    paths = export_history(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))
    data = json.loads(paths[0].read_text())
    chart = json.loads(paths[4].read_text())

    assert data["stripes"]["summary"] == (
        "Warmest: 2024 (+2.4°); coldest: 1881 (−3.4°). The 5 warmest years are all since 1881."
    )
    labels = chart["xAxis"]["data"]
    assert (labels[0], labels[-1], len(labels)) == ("1881", "2025", 145)  # every year, also the gaps
    stripes, values = (series["data"] for series in chart["series"])
    assert stripes[2] is None and values[2] is None  # 1883: no value at the source, no stripe
    assert STRIPE_COLOURS.index(stripes[0]["itemStyle"]["color"]) < 4  # 1881, colder than normal: a blue
    assert STRIPE_COLOURS.index(stripes[-2]["itemStyle"]["color"]) >= 4  # 2024, warmer: a red
    assert values[-2:] == [2.4, 1.4]


def test_today_among_the_years(cfg):
    paths = export_history(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))
    place = json.loads(paths[0].read_text())["on_this_day"]["place"]
    chart = json.loads(paths[2].read_text())

    # The years with both values: 1998 (mean −13.72), 2023 (−0.5), 2008 (8.52); not 2000 (none), 2024 (the min only)
    # and not 2023-12-05 (another day). Today's forecast −1 … 2 has the mean 0.5: warmer than 2 of the 3 years.
    assert place == {"warmer_than_pct": 67, "first_year": 1998, "years": 3}
    (dots,) = chart["series"]
    assert [d["name"] for d in dots["data"]] == ["1998: −13.7°", "2023: −0.5°", "2008: +8.5°"]  # coldest first
    assert [d["value"] for d in dots["data"]] == [[-13.5, 1], [-0.5, 1], [8.5, 1]]  # the middle of a 1° column
    # Above the normal mean of the day ((−3.84 + 0.55) / 2 = −1.6) warm, below it cold.
    assert [d["itemStyle"]["color"] for d in dots["data"]] == [COLOURS["cold"], COLOURS["warm"], COLOURS["warm"]]
    assert dots["markLine"]["data"] == [{"xAxis": 0.5}]  # today
    assert (chart["xAxis"]["min"], chart["xAxis"]["max"]) == (-15, 10)
    assert chart["dataZoom"] == [] and chart["tooltip"]["formatter"] == "{b}"


def test_without_a_forecast_today_is_not_placed(cfg):
    paths = export_history(cfg, datetime(2026, 12, 1, 12, 0, tzinfo=UTC))

    assert json.loads(paths[0].read_text())["on_this_day"]["place"]["warmer_than_pct"] is None
    assert json.loads(paths[2].read_text())["series"][0]["markLine"] == {"data": []}


def test_the_trend_of_the_days_around_this_day(cfg):
    paths = export_history(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))
    data = json.loads(paths[0].read_text())["day_trend"]
    chart = json.loads(paths[-1].read_text())

    # An exact line: 1 °C a year = 10 °C per 10 years, with no spread, so the 95 % range is the line itself.
    assert data == {
        "chart": "history-day-trend",
        "days": 15,
        "window": "27 Nov – 11 Dec",
        "first_year": 1881,
        "last_year": 1884,  # not 2026 (this year's window is not complete) and not the 5 Dec row
        "years": 3,
        "per_decade_c": 10.0,
        "low_c": 10.0,
        "high_c": 10.0,
        "clear": True,
        "summary": "Warmer by 10.0° every 10 years since 1881.",
    }
    assert chart["xAxis"]["data"] == ["1881", "", "", "1884"]  # the first and the last year, at the ends
    assert {"interval": 0, "alignMinLabel": "left", "alignMaxLabel": "right"}.items() <= chart["xAxis"][
        "axisLabel"
    ].items()
    dots, line = (series["data"] for series in chart["series"])
    assert dots[2] is None  # 1883 a gap
    assert [d["name"] for d in (dots[0], dots[3])] == ["1881: −3.0°", "1884: 0.0°"]
    assert line == [-3.0, -2.0, -1.0, 0.0]  # the trend runs through the gap
    assert chart["dataZoom"] == [] and chart["tooltip"]["formatter"] == "{b}"


def test_the_trend_labels_the_ends_and_the_round_years_between():
    # User, 2026-12-05: "2020", 4 years before the end, stuck out past the plot; a round year that close to an end
    # is left out, the last year stands at the end instead.
    labels = trend_labels(1881, 2024)
    assert [label for label in labels if label] == ["1881", "1920", "1960", "2000", "2024"]
    assert len(labels) == 2024 - 1881 + 1
    assert [label for label in trend_labels(1881, 2036) if label] == ["1881", "1920", "1960", "2000", "2036"]
    assert [label for label in trend_labels(1881, 2056) if label][-2:] == ["2040", "2056"]


def test_without_years_around_the_day_there_is_no_trend(cfg):
    paths = export_history(cfg, datetime(2026, 12, 1, 12, 0, tzinfo=UTC))

    data = json.loads(paths[0].read_text())["day_trend"]
    assert (data["years"], data["per_decade_c"], data["summary"]) == (0, None, "")
    assert trend([(1881, 1.0), (1882, 2.0)]) is None  # 2 years: no standard error


def test_a_trend_smaller_than_the_spread_of_the_years_can_be_chance():
    # Years that swing ±3° around a line that rises 0.01° a year: the slope is 0.1° per 10 years, the range wide.
    points = [(year, 0.01 * (year - 1900) + (3.0 if year % 2 else -3.0)) for year in range(1900, 2000)]
    fit = trend(points)

    assert fit is not None and fit["margin"] > abs(fit["slope"])
    assert trend_summary(fit, 1900) == (
        "Since 1900: +0.1° every 10 years, but the years differ so much that this can be chance.",
        False,
    )


@pytest.mark.parametrize(("today_mean", "share"), [(-20.0, 0), (-0.5, 33), (9.0, 100), (None, None)])
def test_a_tie_is_not_colder(today_mean, share):
    means = [(1998, -13.72), (2023, -0.5), (2008, 8.52)]

    assert place_json(means, today_mean)["warmer_than_pct"] == share


def test_the_anomaly_chart_shows_the_whole_year_without_zoom(cfg):
    _, chart = export(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))

    assert len(chart["xAxis"]["data"]) == 365 and chart["dataZoom"] == []


@pytest.mark.parametrize(
    ("anomaly", "colour"),
    [(-9.0, 0), (-2.0, 0), (-1.99, 0), (-0.01, 3), (0.0, 4), (0.49, 4), (0.5, 5), (1.99, 7), (2.0, 7), (9.0, 7)],
)
def test_stripe_colour_cuts_the_scale_into_8_classes(anomaly, colour):
    # Scale ±2: classes of 0.5°, below −2 and above +2 the darkest colours.
    assert stripe_colour(anomaly, 2.0) == STRIPE_COLOURS[colour]


def test_warmest_years_never_cut_through_a_tie():
    years = pl.DataFrame(
        {"year": [1975, 1989, 2007, 2008, 2024], "anomaly_temperature_mean_c": [0.6, 0.6, 0.9, 0.6, 2.4]}
    )
    assert warmest_years(years, 2)["year"].to_list() == [2024, 2007]
    assert warmest_years(years, 3)["year"].to_list() == [2024, 2007]  # the 3rd is one of three at +0.6: none
    assert warmest_years(years, 9)["year"].to_list()[:2] == [2024, 2007]
    assert warmest_years(years, 9).height == 5
