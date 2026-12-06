import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import polars as pl
import pytest

from mriaka.build import wet_hour
from mriaka.charts import COLOURS
from mriaka.export import (
    DAYS_AHEAD,
    degree_colours,
    export_daily,
    export_now,
    kyiv_today,
    next_wet_hour,
    temperature_bar,
    two_digit_temperatures,
)

LOCATION = {"name": "Kyiv", "timezone": "Europe/Kyiv", "latitude": 50.45, "longitude": 30.52}


@pytest.fixture
def cfg(tmp_path):
    """A tiny DuckDB file with the relations export.py reads: 20 days of mart_daily, 48 hours of mart_hourly,
    one row of mart_now, the normal of 4 and 5 Dec and the forecast download times."""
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
                   case when i < 2 then null else 12.4 + i end as precipitation_probability_pct,
                   case when i < 2 then null else 6 end as probability_sources,
                   3.34 as wind_speed_ms, 182.6 as wind_direction_deg,
                   73 as weather_code,
                   case when i < 2 then 1 else 7 end as sources,
                   case when i < 2 then 1 else 7 end as temperature_sources,
                   case when i < 2 then 'era5' else 'ecmwf_ifs025,gfs_seamless' end as source_names
            from range(20) as t(i)
        """)
        # 5 Dec: the real values of the mart (2026-12-05); 4 Dec: the same normal, 1° colder.
        con.execute("""
            create table mart_normals as
            select 12 as month, d as day, -4.84 - (5 - d) as temperature_min_c, 2.58 - (5 - d) as temperature_max_c,
                   -1.13 - (5 - d) as temperature_mean_c, -7.17 as mean_anomaly_p10_c, -1.29 as mean_anomaly_p30_c,
                   2.54 as mean_anomaly_p70_c, 4.96 as mean_anomaly_p90_c
            from (values (4), (5)) as t(d)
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
                   -3.04 - i / 10 as temperature_c_low,
                   -1.04 - i / 10 as temperature_c_high,
                   case i when 16 then 0.5 when 11 then 0.05 else 0.0 end as precipitation_mm,
                   case when i between 9 and 10 then 42.6::double when i = 11 then null else 5.0::double end
                       as precipitation_probability_pct,
                   2.96 + i / 10 as wind_speed_ms,
                   case i when 16 then 71 else 3 end as weather_code
            from range(48) as t(i)
        """)
        con.execute("""
            create table mart_now as
            select timestamptz '2026-12-04 09:15+00' as time_utc, true as is_day, -3.24 as temperature_c,
                   -7.38 as apparent_temperature_c, 87.4 as relative_humidity_pct,
                   1028.3 as pressure_msl_hpa, -1.42 as pressure_change_3h_hpa, 100.0 as cloud_cover_pct,
                   4.04 as wind_speed_ms, 319.4 as wind_direction_deg, 0.55::double as uv_index,
                   3 as weather_code, 2 as sources,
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
    today = data["days"][0]  # i = 7: a chance of 19.4 %
    assert (today["precipitation_probability_pct"], today["probability_sources"]) == (19, 6)
    assert data["probability_min_pct"] == 15
    assert today["details"].endswith("rain or snow in 2 of 7 models · chance 19% (6 models)")


def test_the_7_days_chart_shows_every_hour_from_the_current_one(cfg):
    # 22:30 UTC = 00:30 on Sat 5 Dec in Kyiv: the chart starts at the current hour, 00:00, and ends with the data
    # (01:00 on Sun 6 Dec): 26 hours.
    export_daily(cfg, now=datetime(2026, 12, 4, 22, 30, tzinfo=UTC))
    chart = json.loads((Path(cfg["storage"]["site_root"]) / "data" / "charts" / "7-days.json").read_text())
    hours, day_numbers = chart["xAxis"][0]["data"], chart["xAxis"][1]["data"]
    series = {s["name"]: s for s in chart["series"]}

    assert (hours[0], hours[-1], len(hours)) == ("Sat 5, 00:00", "Sun 6, 01:00", 26)
    # The day's number in the middle of its hours; Sun 6 has only 2 hours, too few for its number.
    assert [(i, n) for i, n in enumerate(day_numbers) if n] == [(12, "5")]
    # Nights by the hour's index: sunrise 07:51, sunset 15:54 on 5 Dec (Kyiv); 07:00-08:00 is still night at 07:30.
    nights = [[start["xAxis"], end["xAxis"]] for start, end in series["°C"]["markArea"]["data"]]
    assert nights == [[0, 7], [16, 25]]
    assert series["°C"]["data"][0] == -4.2  # i = 22: −2.04 − 2.2
    assert (series["temperature_c_low"]["data"][0], series["temperature_c_range"]["data"][0]) == (-5.2, 2.0)
    assert set(series["Precip. mm"]["data"]) == {0.0}  # the snow at 16:00 UTC on 4 Dec is before the chart


def test_the_line_of_the_7_days_chart_is_coloured_by_degrees():
    # From +2° (offset 0) to −2° (offset 1): +0.75° at 0.3125, 0° in the middle, −0.75° at 0.6875.
    stops = [(s["offset"], s["color"]) for s in degree_colours([2.0, -1.0, -2.0])["colorStops"]]
    assert stops == [
        (0.0, COLOURS["warm"]),
        (0.3125, COLOURS["warm"]),
        (0.5, COLOURS["text"]),
        (0.6875, COLOURS["cold"]),
        (1.0, COLOURS["cold"]),
    ]
    # A week below 0°: the stops of 0° are at the top of the line, all of it is blue.
    assert {s["offset"] for s in degree_colours([-3.0, -5.0])["colorStops"][:4]} == {0.0}
    assert degree_colours([-1.0, -1.0]) == COLOURS["cold"]  # a flat line has no height for a gradient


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


def test_now_has_the_wind_of_tomorrow_and_not_of_each_hour(cfg):
    now = json.loads(export_now(cfg, now=datetime(2026, 12, 4, 9, 40, tzinfo=UTC)).read_text())
    assert "wind_speed_ms" not in now["hours"][0]  # the page shows no wind in the next hours
    assert "precipitation_mm" not in now["hours"][0]  # the icon says rain or snow; the amount was not clear
    assert (now["tomorrow"]["wind_speed_ms"], now["tomorrow"]["wind_direction_deg"]) == (3.3, 183.0)
    # The chance of rain or snow, a whole percent, for the card's precipitation badge (design canvas AO4).
    assert now["tomorrow"]["precipitation_probability_pct"] == 19


def test_now_has_the_uv_index_and_no_dew_point(cfg):
    now = json.loads(export_now(cfg, now=datetime(2026, 12, 4, 9, 40, tzinfo=UTC)).read_text())["now"]

    assert now["uv_index"] == 0.55  # as the API gives it: the page rounds it once, to a whole number
    assert "dew_point_c" not in now  # the UV row took the dew point's place on the page


def test_now_has_the_chance_of_rain_or_snow_of_each_hour(cfg):
    now = json.loads(export_now(cfg, now=datetime(2026, 12, 4, 9, 40, tzinfo=UTC)).read_text())
    # From 10:00 UTC (i = 10): 42.6 % → whole 43; i = 11 has no model with the chance; then 5 %.
    assert [h["precipitation_probability_pct"] for h in now["hours"]][:3] == [43, None, 5]
    assert now["probability_min_pct"] == 15  # the page shows a chance from 15 % on, as 7 days


def test_now_has_the_normal_of_today_and_the_sky_marks(cfg):
    now = json.loads(export_now(cfg, now=datetime(2026, 12, 4, 9, 40, tzinfo=UTC)).read_text())
    # The Kyiv date 4 Dec, not 5 Dec: its normal is 1° colder in the fixture.
    assert now["normal"] == {
        "temperature_min_c": -5.84,
        "temperature_max_c": 1.58,
        "temperature_mean_c": -2.13,
        "mean_anomaly_p10_c": -7.17,
        "mean_anomaly_p30_c": -1.29,
        "mean_anomaly_p70_c": 2.54,
        "mean_anomaly_p90_c": 4.96,
    }
    sky = now["sun"]["sky"]
    # From the night before 4 Dec to the sunrise of 5 Dec; the card turns to day in the morning blue hour
    # (06:41 Kyiv = 04:41 UTC) and to night in the evening one (16:54 Kyiv; on 3 Dec 16:55).
    assert [m["time"][:16] for m in sky if m["night"]] == [
        "2026-12-03T14:55",
        "2026-12-03T21:48",
        "2026-12-04T14:54",
        "2026-12-04T21:48",
    ]
    assert next(m["time"][11:16] for m in sky if not m["night"] and m["day_pos"] == 0.0) == "04:41"
    assert all(m["time"].endswith("Z") for m in sky)


def test_without_a_normal_for_today_now_has_none(cfg):
    with duckdb.connect(cfg["storage"]["database"]) as con:
        con.execute("delete from mart_normals")
    assert json.loads(export_now(cfg, now=datetime(2026, 12, 4, 9, 40, tzinfo=UTC)).read_text())["normal"] is None


def hours_of_today(mm: list[float]) -> pl.DataFrame:
    """Hours from 00:00 Kyiv on 5 Dec 2026, one per value of `mm`, light snow (code 71)."""
    start = datetime(2026, 12, 4, 22, tzinfo=UTC)
    times = [start + timedelta(hours=i) for i in range(len(mm))]
    return pl.DataFrame(
        {
            "time_utc": times,
            "time_kyiv": [t.astimezone(ZoneInfo("Europe/Kyiv")).replace(tzinfo=None) for t in times],
            "precipitation_mm": mm,
            "wind_speed_ms": [3.0] * len(mm),
            "weather_code": [71] * len(mm),
        }
    )


def test_the_temperature_bar_sits_on_the_week_and_its_colours_on_degrees():
    # The week −6 … +6: a day −3 … +3 is the middle half; 0 °C is its middle, so the two light stops (±0.75 °C)
    # are 12.5 % around 50 %, and the full colours (±5.75 °C) lie outside the bar.
    assert temperature_bar(-3.0, 3.0, -6.0, 6.0) == {"left": 25.0, "width": 50.0, "stops": [-45.8, 37.5, 62.5, 145.8]}
    # The coldest day of the week starts at 0 %, the warmest ends at 100 %.
    assert temperature_bar(-6.0, -1.0, -6.0, 6.0)["left"] == 0.0
    warmest = temperature_bar(1.0, 6.0, -6.0, 6.0)
    assert warmest["left"] + warmest["width"] == 100.0
    # One temperature all week: no division by zero, the whole track.
    assert temperature_bar(2.0, 2.0, 2.0, 2.0) == {"left": 0.0, "width": 100.0, "stops": [0.0, 0.0, 0.0, 0.0]}


@pytest.mark.parametrize(
    ("lows", "highs", "two_digits"),
    [
        ([-4.4, -6.3], [0.5, -4.2], False),
        ([-9.6, -3.0], [1.0, 2.0], True),
        ([1.0], [9.4], False),
        ([1.0], [10.4], True),
    ],
)
def test_two_digit_temperatures_follow_the_shown_whole_degrees(lows, highs, two_digits):
    days = pl.DataFrame({"temperature_min_c": lows, "temperature_max_c": highs})
    assert two_digit_temperatures(days) is two_digits


def test_light_snow_spread_over_the_day_is_not_dry():
    today = date(2026, 12, 5)
    # Every hour below 0.1 mm, together 0.86 mm (the forecast of 5 Dec 2026): "light snow on and off", not "dry".
    thin = next_wet_hour(hours_of_today([0.09, 0.05] * 6 + [0.0] * 12 + [0.02]), today)
    assert thin == {"time": None, "now": False, "on_and_off": True, "weather_code": 71}
    assert wet_hour(thin, "Europe/Kyiv") == {"icon": "flake", "kind": "snow", "text": "on and off"}
    # Below 0.1 mm together: dry. Hours of tomorrow do not count.
    assert next_wet_hour(hours_of_today([0.01] * 5 + [0.0] * 19 + [0.5]), today) is None
    assert wet_hour(None, "Europe/Kyiv") is None  # dry says nothing (user, 2026-12-06)
    # A wet hour: "snow from 02:00".
    wet = next_wet_hour(hours_of_today([0.0, 0.0, 0.2]), today)
    assert wet_hour(wet, "Europe/Kyiv") == {"icon": "flake", "kind": "snow", "text": "from 02:00"}


def test_the_rain_line_does_not_repeat_the_weather_now():
    # The line above says "Light snow" (code 71): "light snow on and off" and "snow now" would only repeat it.
    thin = {"time": None, "now": False, "on_and_off": True, "weather_code": 71}
    now = {"time": "2026-12-05T00:00:00Z", "now": True, "on_and_off": False, "weather_code": 73}
    later = {"time": "2026-12-05T16:00:00Z", "now": False, "on_and_off": False, "weather_code": 73}
    assert wet_hour(thin, "Europe/Kyiv", 71) is None and wet_hour(now, "Europe/Kyiv", 71) is None
    assert wet_hour(later, "Europe/Kyiv", 71) == {
        "icon": "flake",
        "kind": "snow",
        "text": "from 18:00",
    }  # a change: it stays
    assert wet_hour(thin, "Europe/Kyiv", 61) == {
        "icon": "flake",
        "kind": "snow",
        "text": "on and off",
    }  # rain now, snow later: another kind
    assert wet_hour(thin, "Europe/Kyiv", 3) == {"icon": "flake", "kind": "snow", "text": "on and off"}  # dry now
    assert wet_hour(None, "Europe/Kyiv", 71) is None
    # Rain gets the drop, as on the Tomorrow badge.
    rain = {**later, "weather_code": 63}
    assert wet_hour(rain, "Europe/Kyiv", 3) == {"icon": "drop", "kind": "rain", "text": "from 18:00"}
