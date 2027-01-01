import json
from datetime import UTC, datetime

import duckdb
import polars as pl
import pytest

from mriaka.charts import COLOURS
from mriaka.export_cgo import STRIPE_COLOURS, rolling_means, stripe_colour, trend_json, warmest_years
from mriaka.export_history import (
    RAIN_STRIPE_COLOURS,
    air_json,
    export_history,
    place_json,
    rain_step,
    scale_part,
    seasons_json,
    temperature_step,
)

LOCATION = {"name": "Kyiv", "timezone": "Europe/Kyiv", "latitude": 50.45, "longitude": 30.52}


@pytest.fixture
def cfg(tmp_path):
    """A tiny DuckDB file with the relations export_history.py reads.

    mart_on_this_day: 1 Dec, 4 Dec and 29 Feb.
    mart_station_daily: 4 Dec of 1998 (the record low), 2000 (no temperature), 2008 (the record high), 2023 and
    2024 (the min only).
    mart_cgo_monthly: 14 months from Oct 2025, the newest without a mean yet; anomalies −2° … +10°.
    mart_cgo_yearly: 1881–2025 with only five years, so 1883 and 1885–2023 are gaps.
    mart_stripes_yearly: the same years (the older ones of NOAA have a dbt unit test).
    mart_daily: today's forecast for 4 Dec only (−1° … 2°, 3 mm).
    mart_rain_daily: 4 Dec of 1881 (0 mm), 1995 (0.5), 2000 (1.0), 2005 (4.0), 2010 (10.0) and 2026 (this year, not
    counted); three wet days near it (1999-12-08 2 mm, 2001-11-30 3 mm) or not (2003-12-20, 16 days away).
    mart_climate_yearly: the rain of 1990 (500 mm), 1995 (700) and 2000 (600).
    mart_cgo_seasonal and mart_air_month_hour: empty (seasons_json and air_json have their own tests).
    """
    database = tmp_path / "mriaka.duckdb"
    with duckdb.connect(database) as con:
        con.execute("set TimeZone = 'UTC'")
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
            select *, 9.0 + anomaly_temperature_mean_c as temperature_mean_c, 9.0 as normal_temperature_mean_c
            from (values (1881, -3.4), (1882, -1.0), (1884, 0.3), (2024, 2.4), (2025, 1.4))
                as t(year, anomaly_temperature_mean_c)
        """)
        con.execute("create table mart_stripes_yearly as from mart_cgo_yearly")
        con.execute("""
            create table mart_daily as
            select date '2026-12-04' as kyiv_date, 'forecast' as kind, -1.0::double as temperature_min_c,
                   2.0::double as temperature_max_c, 3.0::double as precipitation_mm
        """)
        con.execute("""
            create table mart_rain_daily as
            select kyiv_date, make_date(2000, month(kyiv_date), day(kyiv_date)) as calendar_day,
                   year(kyiv_date) as year, precipitation_mm::double as precipitation_mm
            from (values (date '1881-12-04', 0.0), (date '1995-12-04', 0.5), (date '2000-12-04', 1.0),
                         (date '2005-12-04', 4.0), (date '2010-12-04', 10.0), (date '2026-12-04', 99.0),
                         (date '1999-12-08', 2.0), (date '2001-11-30', 3.0), (date '2003-12-20', 50.0))
                as t(kyiv_date, precipitation_mm)
        """)
        con.execute("""
            create table mart_climate_yearly as
            select year::bigint as year, precipitation_mm::double as precipitation_mm,
                   null::bigint as hot_days, null::bigint as ice_days
            from (values (1990, 500.0), (1995, 700.0), (2000, 600.0)) as t(year, precipitation_mm)
        """)
        con.execute(
            "create table mart_cgo_seasonal as select 1900 as season_year, 'winter' as season, 1.0 as temperature_mean_c"
            " where false"
        )
        con.execute(
            "create table mart_air_month_hour as select 1 as month, 0 as hour_kyiv, 1.0 as pm2_5_ugm3,"
            " 2013 as first_year, 2026 as last_year where false"
        )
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
    assert (day["normal_min_c"], day["normal_max_c"], day["normal_precipitation_mm"]) == (-3.8, 0.6, 1.5)
    assert (day["first_year"], day["last_year"], day["years"]) == (1881, 2023, 140)
    assert data["updated_at"] == "2026-12-04T09:17:03Z"


def test_the_normal_and_today_on_the_scale_of_the_records(cfg):
    day = export(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))[0]["on_this_day"]

    # Record low −18.44 = 0 %, record high 12.04 = 100 %: the normal −3.84 … 0.55, today −1 … 2.
    assert (day["today_min_c"], day["today_max_c"]) == (-1.0, 2.0)
    assert day["scale"] == {"normal": {"left": 47.9, "width": 14.4}, "today": {"left": 57.2, "width": 9.8}}


def test_the_glow_says_where_today_is_against_the_normal(cfg):
    data = export(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))[0]

    # Today's mean 0.5°, the normal −1.6°. The glow sits in the middle of today's frame.
    assert data["on_this_day"]["glow"] == {"class": "glow-warmer", "x": 62.1}
    assert data["rain"]["glow"] == {"class": "glow-usual", "x": 19.9}
    assert [temperature_step(t, 0.0) for t in (-2.0, -1.9, 1.94, 1.96)] == ["colder", "usual", "usual", "warmer"]
    # The band is that of a wet day (shown as 2 … 5 mm): a dry or a nearly dry day is not unusual, so no glow.
    assert [rain_step(mm, (2.3, 5.4)) for mm in (None, 0.0, 1.9, 2.0, 5.0, 5.1)] == [
        None,
        None,
        None,
        "usual",
        "usual",
        "wetter",
    ]


def test_a_value_beyond_a_record_stays_at_the_end_of_the_scale():
    assert scale_part(-25.0, -15.0, -20.0, 10.0) == {"left": 0.0, "width": 16.7}
    assert scale_part(5.0, 14.0, -20.0, 10.0) == {"left": 83.3, "width": 16.7}
    assert scale_part(None, 1.0, -20.0, 10.0) is None


def test_the_last_12_months_of_the_station(cfg):
    paths = export_history(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))
    data = json.loads(paths[0].read_text())

    assert [p.name for p in paths] == [
        "history.json",
        "history-this-day.json",
        "history-rain-this-day.json",
        "history-months.json",
        "history-stripes.json",
        "history-rain-stripes.json",
    ]  # no history-trend.json: five ЦГО years are too few for a line
    months = data["cgo"]["months"]
    # The newest month without a mean is skipped: Oct 2025 is too old, Nov 2025 … Oct 2026 are the 12.
    assert [m["label"] for m in (months[0], months[-1])] == ["Nov 2025", "Oct 2026"]
    # The month near normal is not counted as warmer: 10, not 11.
    assert data["cgo"]["summary"] == "10 of 12 months warmer than the 1991–2020 normal"
    first = months[0]
    assert (first["mean_text"], first["difference_text"], first["temperature_class"]) == ("0.0°", "−1.0°", "text-cold")
    chart = json.loads(paths[3].read_text())
    # Every bar shows its number with one decimal, "−1.0°" and not "−1°" (the JSON value is −1): above a warm bar,
    # below a cold one (Nov 2025).
    bars = chart["series"][0]
    assert bars["data"][0]["label"] == {"formatter": "−1.0°", "position": "bottom"}
    assert "position" not in bars["data"][1]["label"]


def test_the_warming_stripes(cfg):
    paths = export_history(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))
    data = json.loads(paths[0].read_text())
    chart = json.loads(paths[4].read_text())

    assert data["stripes"]["summary"] == "The 5 warmest years are all since 1881"
    labels = chart["xAxis"]["data"]
    assert (labels[0], labels[-1], len(labels)) == ("1881", "2025", 145)  # every year, also the gaps
    stripes, values = (series["data"] for series in chart["series"])
    assert stripes[2] is None and values[2] is None  # 1883: no value at the source, no stripe
    assert STRIPE_COLOURS.index(stripes[0]["itemStyle"]["color"]) < 4  # 1881, colder than normal: a blue
    assert STRIPE_COLOURS.index(stripes[-2]["itemStyle"]["color"]) >= 4  # 2024, warmer: a red
    assert values[-2:] == [2.4, 1.4]


def test_the_trend_of_the_years():
    # 1950-2025 on two exact lines: +0.1° per 10 years to 1975, +0.7° since 1976; 1981 missing, as at ЦГО.
    years = [y for y in range(1950, 2026) if y != 1981]
    means = [7.0 + 0.01 * (y - 1950) if y < 1976 else 7.0 + 0.07 * (y - 1976) for y in years]
    frame = pl.DataFrame({"year": years, "temperature_mean_c": means, "normal_temperature_mean_c": [8.0] * len(years)})

    assert trend_json(frame, frame)["lead"].endswith(", +0.7° since 1976")
    old = frame.filter(pl.col("year") < 1980)
    assert trend_json(old, frame)["lead"] == "+0.1° every 10 years since 1950"  # 4 years since
    rolling = rolling_means(frame)
    # 1985 takes 1981-1990 without the missing 1981 (9 years, 7.7°); a gap taken as 0° would pull it down.
    assert rolling[1985 - 1950] == 7.7
    # 2022 still has 8 years (2018-2025), 2023 only 7: no value.
    assert rolling[2022 - 1950] is not None and rolling[2023 - 1950] is None


def test_today_among_the_years(cfg):
    paths = export_history(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))
    place = json.loads(paths[0].read_text())["on_this_day"]["place"]
    chart = json.loads(paths[1].read_text())

    # The years with both values: 1998 (mean −13.72), 2023 (−0.5), 2008 (8.52); not 2000 (none), 2024 (the min only)
    # and not 2023-12-05 (another day). Today's forecast −1 … 2 has the mean 0.5: warmer than 2 of the 3 years.
    assert place == {"warmer_than_pct": 67, "first_year": 1998, "years": 3}
    (dots,) = chart["series"]
    assert [d["name"] for d in dots["data"]] == ["1998: −13.7°", "2023: −0.5°", "2008: +8.5°"]  # coldest first
    # The 1° columns start at the normal mean of the day ((−3.84 + 0.55) / 2 = −1.645), so a column is all warm or all
    # cold: a dot is in the middle of its column, e.g. 2023 (−0.5) in −1.645 … −0.645, at −0.15.
    assert [d["value"] for d in dots["data"]] == [[-14.14, 1], [-0.15, 1], [8.86, 1]]
    # Above the normal warm, below it cold: 2023 is below 0° but warm.
    assert [d["itemStyle"]["color"] for d in dots["data"]] == [COLOURS["cold"], COLOURS["warm"], COLOURS["warm"]]
    assert [end["coord"][0] for end in dots["markLine"]["data"][0]] == [0.5, 0.5]  # today
    assert (chart["xAxis"]["min"], chart["xAxis"]["max"]) == (-15, 10)
    assert chart["dataZoom"] == [] and chart["tooltip"]["formatter"] == "{b}"


def test_without_a_forecast_today_is_not_placed(cfg):
    paths = export_history(cfg, datetime(2026, 12, 1, 12, 0, tzinfo=UTC))
    day = json.loads(paths[0].read_text())["on_this_day"]

    assert day["today_min_c"] is None and day["scale"]["today"] is None and day["glow"] is None
    assert day["scale"]["normal"] is not None
    assert day["place"]["warmer_than_pct"] is None
    assert json.loads(paths[1].read_text())["series"][0]["markLine"] == {"data": []}


def test_the_rain_of_this_day_among_the_years(cfg):
    paths = export_history(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))
    rain = json.loads(paths[0].read_text())["rain"]
    chart = json.loads(paths[2].read_text())

    # Under 1 mm: 1881 and 1995; 1 mm is already wet. This year (2026) and the other days are not counted.
    assert (rain["first_year"], rain["last_year"], rain["years"], rain["dry_years"], rain["wet_years"]) == (
        1881,
        2010,
        5,
        2,
        3,
    )
    assert rain["lead"] == "Today's 3.0 mm is more than on this day in 60 % of the years since 1881"  # 0, 0.5 and 1 mm
    # A usual wet day: the middle half of the wet days within ±7 days in 1991–2020 (1, 2, 3, 4 and 10 mm; not 1881,
    # not the 50 mm 16 days away). The scale ends at the record (15.06 mm, mart_on_this_day).
    assert rain["usual"] == {"low_mm": 2, "high_mm": 4}
    assert rain["record"] == {"value_mm": 15.1, "year": 1886}
    assert rain["scale"] == {"usual": {"left": 13.3, "width": 13.3}, "today": {"left": 19.9, "width": 0.0}}
    # The chart: only the wet years, each in the middle of its log column (1.25 times wider each): 1 mm in column 0
    # (1.118), 4 mm in 6 (4.265), 10 mm in 10 (10.413); the axis ends at 20 mm, past the last dot, not at 10.
    (dots,) = chart["series"]
    assert [(d["name"], d["value"]) for d in dots["data"]] == [
        ("2000: 1.0 mm", [1.118, 1]),
        ("2005: 4.0 mm", [4.265, 1]),
        ("2010: 10.0 mm", [10.413, 1]),
    ]
    assert (chart["xAxis"]["type"], chart["xAxis"]["min"], chart["xAxis"]["max"]) == ("log", 1.0, 20)
    assert [end["coord"][0] for end in dots["markLine"]["data"][0]] == [3.0, 3.0]


def test_the_rain_stripes_against_their_own_normal(cfg):
    paths = export_history(cfg, datetime(2026, 12, 4, 12, 0, tzinfo=UTC))
    stripes = json.loads(paths[0].read_text())["rain_stripes"]
    chart = json.loads(paths[5].read_text())

    # The normal is the mean of the years in 1991–2020 (1995 and 2000), not of all the years.
    assert stripes["normal_mm"] == 650
    stripes_data, values = (series["data"] for series in chart["series"])
    # The axis is the one of the temperature stripes, 1881–2025, so a year is at the same place in both rows.
    assert chart["xAxis"]["data"] == json.loads(paths[4].read_text())["xAxis"]["data"]
    assert (values[109], values[114], values[110]) == (-150, 50, None)  # whole mm; 1991 a gap
    assert RAIN_STRIPE_COLOURS.index(stripes_data[109]["itemStyle"]["color"]) < 4  # 1990, drier: a brown
    assert chart["tooltip"]["formatter"] == "{b0}: {c1} mm from normal"


def test_the_seasons_then_and_now():
    years = range(1900, 1960)
    seasons = pl.DataFrame(
        [
            (y, season, (-4.96 if y < 1930 else -2.04) if season == "winter" else 10.0)
            for y in years
            for season in ("winter", "spring", "summer", "autumn")
        ]
        + [(1960, "winter", 0.0)],  # 1960 has one season only: not a year of the periods
        schema=["season_year", "season", "temperature_mean_c"],
        orient="row",
    )
    days = pl.DataFrame(
        {
            "year": list(years),
            "hot_days": [None if y == 1950 else 10 if y < 1930 else 20 for y in years],  # a gap is skipped, not 0
            "ice_days": [None] * len(years),
        }
    )
    data = seasons_json(seasons, days)

    assert data["periods"] == ["1900–1929", "1930–1959"]
    winter, spring, summer, _ = data["seasons"]
    # The change of the rounded means (−5.0 → −2.0: +3.0), not of the exact ones (+2.9).
    assert (winter["change_text"], winter["range_text"]) == ("+3.0°", "−5.0° → −2.0°")
    assert spring["change_class"] == "text-sec" and winter["days"] is None
    assert summer["days"]["text"] == "10 → 20"
    assert data["lead"] == "1930–1959 against 1900–1929"  # not every season warmer
    assert seasons_json(seasons.filter(pl.col("season_year") < 1959), days) == {"seasons": []}  # 59 years


@pytest.mark.parametrize(("today_mean", "share"), [(-0.5, 33), (None, None)])
def test_a_tie_is_not_colder(today_mean, share):
    means = [(1998, -13.72), (2023, -0.5), (2008, 8.52)]

    assert place_json(means, today_mean)["warmer_than_pct"] == share


@pytest.mark.parametrize(
    ("anomaly", "colour"),
    [(-9.0, 0), (-0.01, 3), (0.0, 4), (9.0, 7)],  # the two ends and both sides of 0°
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


def test_the_air_says_when_it_is_cleanest_and_dustiest():
    values = {(2, 20): 20.4, (7, 15): 7.4}  # every other cell: 10
    cells = pl.DataFrame(
        [
            {"month": m, "hour_kyiv": h, "pm2_5_ugm3": values.get((m, h), 10.0), "first_year": 2013, "last_year": 2026}
            for m in range(1, 13)
            for h in range(24)
        ]
    )
    data = air_json(cells)

    assert data["lead"] == "The dustiest air is on winter evenings, the cleanest on summer afternoons"
    assert data["cleanest"] == {"month": "Jul", "hour": 15, "time": "15:00", "ugm3": 7}
    assert data["dustiest"] == {"month": "Feb", "hour": 20, "time": "20:00", "ugm3": 20}
    assert (data["months"][1]["hours"][20], data["months"][6]["hours"][15], data["months"][0]["hours"][0]) == (
        100,
        0,
        20,
    )
    assert air_json(cells.head(287)) == {"months": []}  # an hour without data: no block, not a wrong one
