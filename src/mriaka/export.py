"""Export the dbt marts to the small JSON files the site is built from.

    uv run python -m mriaka.export [--now 2026-12-04T09:17]

Reads data/mriaka.duckdb (read only) after `dbt build`, and the result of `dbt source freshness`
(dbt/target/sources.json) for the warnings; writes site/data/daily.json (the days of Now's Tomorrow card) and
site/data/now.json (Now). The other pages have their own modules (export_months.py, export_history.py), and `main`
runs them all.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from mriaka.export_common import (
    Export,
    dbt_var,
    kyiv_today,
    read_rows,
    read_updated_at,
    read_warnings,
    round_or_none,
    row_at,
    run_cli,
    temperature_bar,
    to_utc_text,
    write_json,
)
from mriaka.export_history import export_history
from mriaka.export_months import export_months
from mriaka.sun import is_daylight, moon_summary, sky_marks, sun_summary
from mriaka.weather_codes import weather

DAYS_AHEAD = 7  # today + 7 days

# Explicit schema: the JSON must not change shape when DuckDB or Polars change a default type.
# `_low` / `_high` = the lowest and the highest model; `wet_sources` of `precipitation_sources` had a wet day.
DAILY_SCHEMA = {
    "kyiv_date": pl.Date,
    "kind": pl.String,
    "temperature_min_c": pl.Float64,
    "temperature_min_c_low": pl.Float64,
    "temperature_min_c_high": pl.Float64,
    "temperature_max_c": pl.Float64,
    "temperature_max_c_low": pl.Float64,
    "temperature_max_c_high": pl.Float64,
    "precipitation_mm": pl.Float64,
    "precipitation_sources": pl.Int64,
    "wet_sources": pl.Int64,
    "precipitation_probability_pct": pl.Float64,
    "probability_sources": pl.Int64,
    "wind_speed_ms": pl.Float64,
    "wind_direction_deg": pl.Float64,
    "weather_code": pl.Int64,
    "sources": pl.Int64,
    "temperature_sources": pl.Int64,
    "source_names": pl.String,
}

# Now shows the chance of rain or snow only from this % on (user, 2026-12-05): a smaller chance would only fill the
# line with numbers. The columns of the 7 days need more (user, 2026-12-28): there the temperature is the accent.
PROBABILITY_MIN_PCT = 15
DAYS_PROBABILITY_MIN_PCT = 30

# The least distance from 0 °C (°C) at which a day's bar has its full colour (column_stops).
FULL_COLOUR_MIN_C = 3.0

HOURS_AHEAD = 24  # the Now page: the next rain of today, and the hours over the city (build.hours_scene shows 12)

NOW_SCHEMA = {
    "time_utc": pl.Datetime("us", "UTC"),
    "is_day": pl.Boolean,
    "temperature_c": pl.Float64,
    "apparent_temperature_c": pl.Float64,
    "relative_humidity_pct": pl.Float64,
    "pressure_msl_hpa": pl.Float64,
    "pressure_change_3h_hpa": pl.Float64,
    "wind_speed_ms": pl.Float64,
    "wind_direction_deg": pl.Float64,
    "uv_index": pl.Float64,
    "european_aqi": pl.Float64,
    "weather_code": pl.Int64,
    "sources": pl.Int64,
    "ingested_at": pl.Datetime("us", "UTC"),
}

HOURLY_SCHEMA = {
    "time_utc": pl.Datetime("us", "UTC"),
    "time_kyiv": pl.Datetime("us"),
    "temperature_c": pl.Float64,
    "temperature_c_low": pl.Float64,
    "temperature_c_high": pl.Float64,
    "precipitation_mm": pl.Float64,
    "precipitation_probability_pct": pl.Float64,
    "wind_speed_ms": pl.Float64,
    "weather_code": pl.Int64,
}


def read_daily(con: duckdb.DuckDBPyConnection, first: date, last: date) -> pl.DataFrame:
    sql = f"select {', '.join(DAILY_SCHEMA)} from mart_daily where kyiv_date between ? and ? order by kyiv_date"
    return read_rows(con, sql, DAILY_SCHEMA, [first, last])


def column_stops(week_low: float, week_high: float) -> tuple[float, float, float, float]:
    """The colour stops (°C) of the days' bars, on the week's own range (user, 2026-12-28): the frost blue in full at
    the week's lowest, the warm red in full at its highest, both palest at 0 °C with a step there (the colours:
    design.css .temp-bar). A week on one side of 0 °C is palest at its end nearest to 0 °C. A side that hardly passes
    0 °C stays pale: −0.5 °C, shown as "0°", must not be the full frost blue."""
    palest = min(max(0.0, week_low), week_high)
    return (
        min(week_low, palest - FULL_COLOUR_MIN_C),
        palest,
        palest,
        max(week_high, palest + FULL_COLOUR_MIN_C),
    )


def to_json(
    days: pl.DataFrame,
    updated_at: datetime,
    location: dict[str, Any],
    warnings: list[dict[str, str | None]],
) -> dict[str, Any]:
    """The days of Now's Tomorrow card: one entry per Kyiv day, its bar on the week's scale (`temperature_column`)."""
    # .item() of a one-value frame: Series.min() is typed as any scalar (a date too), which mypy cannot pass as float.
    week_low = float(days.select(pl.col("temperature_min_c").min()).item())
    week_high = float(days.select(pl.col("temperature_max_c").max()).item())
    stops = column_stops(week_low, week_high)
    return {
        "location": location["name"],
        "timezone": location["timezone"],
        "updated_at": to_utc_text(updated_at),
        "warnings": warnings,
        "wet_day_mm": dbt_var("wet_day_mm"),  # a wet day: this much in one model's day
        "probability_min_pct": DAYS_PROBABILITY_MIN_PCT,
        # Where 0 °C sits on the week's scale (the dashed line of the columns), none when the week does not cross it.
        "zero_pct": round(-week_low / (week_high - week_low) * 100, 1) if week_low < 0 < week_high else None,
        "days": [
            {
                "date": row["kyiv_date"].isoformat(),
                "kind": row["kind"],
                # One decimal: what the page shows; the JSON stays small.
                "temperature_min_c": round(row["temperature_min_c"], 1),
                "temperature_min_c_low": round_or_none(row["temperature_min_c_low"]),
                "temperature_min_c_high": round_or_none(row["temperature_min_c_high"]),
                "temperature_max_c": round(row["temperature_max_c"], 1),
                "temperature_max_c_low": round_or_none(row["temperature_max_c_low"]),
                "temperature_max_c_high": round_or_none(row["temperature_max_c_high"]),
                "temperature_sources": row["temperature_sources"],
                "temperature_column": temperature_bar(
                    row["temperature_min_c"], row["temperature_max_c"], week_low, week_high, stops
                ),
                "precipitation_mm": round_or_none(row["precipitation_mm"]),
                "precipitation_sources": row["precipitation_sources"],
                "wet_sources": row["wet_sources"],
                # Whole %: the models give whole numbers, and the page shows "40%".
                "precipitation_probability_pct": whole_percent(row["precipitation_probability_pct"]),
                "probability_sources": row["probability_sources"],
                "wind_speed_ms": round_or_none(row["wind_speed_ms"]),
                "weather_code": row["weather_code"],
                "sources": row["sources"],
                "source_names": row["source_names"].split(","),
            }
            for row in days.iter_rows(named=True)
        ],
    }


def whole_percent(value: float | None) -> int | None:
    return None if value is None else round(value)


def export_daily(cfg: dict[str, Any], now: datetime) -> Path:
    """Write site/data/daily.json with today (Kyiv), the next DAYS_AHEAD days and the source warnings."""
    location = cfg["location"]
    today = kyiv_today(now, location["timezone"])
    with duckdb.connect(cfg["storage"]["database"], read_only=True) as con:
        days = read_daily(con, today, today + timedelta(days=DAYS_AHEAD))
        updated_at = read_updated_at(con)
    if days.is_empty() or days["kyiv_date"][0] != today:
        raise ValueError(f"mart_daily has no row for today ({today}): is the forecast missing?")
    warnings = read_warnings(Path(cfg["storage"]["freshness"]), cfg["sources"])
    return write_json(cfg, "daily", to_json(days, updated_at, location, warnings))


def read_now(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    now = read_rows(con, f"select {', '.join(NOW_SCHEMA)} from mart_now", NOW_SCHEMA, [])
    if now.height != 1:
        raise ValueError(f"mart_now has {now.height} rows, not 1: is the current weather missing?")
    return now.row(0, named=True)


def read_hours(con: duckdb.DuckDBPyConnection, first: datetime, last: datetime) -> pl.DataFrame:
    """The hourly consensus from `first` to `last` (UTC, both included), oldest first."""
    sql = f"select {', '.join(HOURLY_SCHEMA)} from mart_hourly where time_utc between ? and ? order by time_utc"
    return read_rows(con, sql, HOURLY_SCHEMA, [first, last])


def next_wet_hour(hours: pl.DataFrame, today: date) -> dict[str, Any] | None:
    """The first hour of the rest of today with at least wet_hour_mm (dbt var): "snow from 18:00". None = dry for the
    rest of today. `hours` starts at the hour of now, so a wet first hour means "it is snowing now".

    Light snow spread over many hours can stay below wet_hour_mm in every hour and still add up (5 Dec 2026: 0.86 mm
    in 24 hours, the wettest hour 0.093 mm), while the day says 0.9 mm and the icons show snow. When the rest of today
    adds up to wet_hour_mm, the smallest amount the page shows, the result says "on and off" (`time` None) with the
    code of the wettest hour."""
    rest = hours.filter(pl.col("time_kyiv").dt.date() == today)
    wet = rest.filter(pl.col("precipitation_mm") >= dbt_var("wet_hour_mm"))
    if wet.is_empty():
        if rest.is_empty() or (rest["precipitation_mm"].sum() or 0) < dbt_var("wet_hour_mm"):
            return None
        wettest = row_at(rest, rest["precipitation_mm"].arg_max())
        return {"time": None, "now": False, "on_and_off": True, "weather_code": wettest["weather_code"]}
    first = wet.row(0, named=True)
    return {
        "time": to_utc_text(first["time_utc"]),
        "now": first["time_utc"] == hours["time_utc"][0],
        "on_and_off": False,
        "weather_code": first["weather_code"],
    }


def falling(hours: pl.DataFrame) -> list[str | None]:
    """What falls in each hour, for the drawing over the city: "rain", "snow", "freezing rain" or None. It falls from
    a chance of PROBABILITY_MIN_PCT on, or with wet_hour_mm (the rain line under the temperature counts the mm, so
    "snow from 18:00" has its snow also when few models give a chance). The kind is the hour's own code, else that of
    the nearest hour with one: the code flips between cloudy and light snow from hour to hour at the same chance."""
    kinds = [weather(code).kind if code is not None else None for code in hours["weather_code"]]
    known = [i for i, kind in enumerate(kinds) if kind]
    wet_mm = dbt_var("wet_hour_mm")
    falls: list[str | None] = []
    for i, (chance, mm) in enumerate(hours.select("precipitation_probability_pct", "precipitation_mm").iter_rows()):
        wet = (whole_percent(chance) or 0) >= PROBABILITY_MIN_PCT or (mm or 0) >= wet_mm
        falls.append((kinds[min(known, key=lambda k: abs(k - i))] if known else "rain") if wet else None)
    return falls


def now_json(
    now: dict[str, Any],
    hours: pl.DataFrame,
    days: pl.DataFrame,
    sun: dict[str, Any],
    moon: dict[str, Any],
    updated_at: datetime,
    location: dict[str, Any],
    warnings: list[dict[str, str | None]],
    sky: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The Now page: the weather now, the rest of today, the hour of now and the next HOURS_AHEAD, the sun, the moon and
    tomorrow. Times are UTC text; the page shows them in Kyiv time."""
    today, tomorrow = days.row(0, named=True), days.row(1, named=True)
    return {
        "location": location["name"],
        "timezone": location["timezone"],
        "updated_at": to_utc_text(updated_at),
        "warnings": warnings,
        "probability_min_pct": PROBABILITY_MIN_PCT,
        "now": {
            "time": to_utc_text(now["time_utc"]),
            "is_day": now["is_day"],
            "temperature_c": round(now["temperature_c"], 1),
            "apparent_temperature_c": round_or_none(now["apparent_temperature_c"]),
            "relative_humidity_pct": round_or_none(now["relative_humidity_pct"], 0),
            "pressure_msl_hpa": round_or_none(now["pressure_msl_hpa"], 0),
            "pressure_change_3h_hpa": round_or_none(now["pressure_change_3h_hpa"]),
            "wind_speed_ms": round_or_none(now["wind_speed_ms"]),
            "wind_direction_deg": round_or_none(now["wind_direction_deg"], 0),
            # Two decimals, as the API gives it: one decimal and then the page's whole number round twice (0.45 -> 0.5 -> 1).
            "uv_index": round_or_none(now["uv_index"], 2),
            "european_aqi": round_or_none(now["european_aqi"], 1),
            "weather_code": now["weather_code"],
            "sources": now["sources"],
        },
        "today": {
            "date": today["kyiv_date"].isoformat(),
            "temperature_min_c": round(today["temperature_min_c"], 1),
            "temperature_max_c": round(today["temperature_max_c"], 1),
            "precipitation_mm": round_or_none(today["precipitation_mm"]),
            "next_wet_hour": next_wet_hour(hours, today["kyiv_date"]),
        },
        "hours": [
            {
                "time": to_utc_text(row["time_utc"]),
                "temperature_c": round(row["temperature_c"], 1),
                "weather_code": row["weather_code"],
                # The chance of rain or snow in the hour that starts here, whole % as on the days.
                "precipitation_probability_pct": whole_percent(row["precipitation_probability_pct"]),
                "falls": kind,
            }
            for row, kind in zip(hours.iter_rows(named=True), falling(hours), strict=True)
        ],
        "sun": {
            "sunrise": to_utc_text(sun["sunrise"]),
            "sunset": to_utc_text(sun["sunset"]),
            "next_sunrise": to_utc_text(sun["next_sunrise"]),
            "next_sunset": to_utc_text(sun["next_sunset"]),
            "day_length_min": sun["day_length_min"],
            "next_day_length_min": sun["next_day_length_min"],
            "day_length_change_s": sun["day_length_change_s"],
            "week_change_s": sun["week_change_s"],
            "last_night_length_min": sun["last_night_length_min"],
            "night_length_min": sun["night_length_min"],
            # The points of the card's background strip (sun.sky_marks); the page interpolates between them.
            "sky": [{**m, "time": to_utc_text(m["time"])} for m in sky or []],
            # The curve of the day's length over the year and its marks (sun.year_of_days, sun.season_marks).
            "year": sun["year"],
            "year_marks": [{**m, "time": to_utc_text(m["time"])} for m in sun["year_marks"]],
        },
        "moon": {
            "events": [{"time": to_utc_text(t), "kind": kind} for t, kind in moon["events"]],
            "lit_pct": moon["lit_pct"],
            "waxing": moon["waxing"],
            "phase": moon["phase"],
            "next_full": to_utc_text(moon["next_full"]),
            "next_new": to_utc_text(moon["next_new"]),
        },
        "tomorrow": {
            "date": tomorrow["kyiv_date"].isoformat(),
            "temperature_min_c": round(tomorrow["temperature_min_c"], 1),
            "temperature_max_c": round(tomorrow["temperature_max_c"], 1),
            "precipitation_mm": round_or_none(tomorrow["precipitation_mm"]),
            # The chance of rain or snow, in the card's precipitation badge (design canvas AO4, user 2026-12-07).
            "precipitation_probability_pct": whole_percent(tomorrow["precipitation_probability_pct"]),
            "wind_speed_ms": round_or_none(tomorrow["wind_speed_ms"]),
            "wind_direction_deg": round_or_none(tomorrow["wind_direction_deg"], 0),
            "weather_code": tomorrow["weather_code"],
        },
    }


def export_now(cfg: dict[str, Any], now: datetime) -> Path:
    """Write site/data/now.json (the Now page)."""
    location = cfg["location"]
    today = kyiv_today(now, location["timezone"])
    now_hour = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    with duckdb.connect(cfg["storage"]["database"], read_only=True) as con:
        current = read_now(con)
        hours = read_hours(con, now_hour, now_hour + timedelta(hours=HOURS_AHEAD))
        days = read_daily(con, today, today + timedelta(days=1))
        # "Updated" on Now: the newest download it shows. The current weather comes every 20 minutes, the forecast
        # (the next hours) every hour, so the forecast time alone would stay at :17 all hour.
        updated_at = max(read_updated_at(con), current["ingested_at"].replace(microsecond=0))
    if hours.height < HOURS_AHEAD + 1 or hours["time_utc"][0] != now_hour:
        raise ValueError(f"mart_hourly has no forecast from {now_hour:%Y-%m-%d %H:%M} UTC on: is the forecast old?")
    if days.height < 2 or days["kyiv_date"][0] != today:
        raise ValueError(f"mart_daily has no rows for today and tomorrow ({today}): is the forecast missing?")
    lat, lon = location["latitude"], location["longitude"]
    # Day or night of the weather block: the sun at the build time (sun.py), as the hours and the sun card, not the
    # source's `is_day` (a 15-minute step: on 18 Dec 15:45 day and 16:00 night, sunset 15:54; user, 2026-12-18).
    current = {**current, "is_day": is_daylight(now, lat, lon, today)}
    warnings = read_warnings(Path(cfg["storage"]["freshness"]), cfg["sources"])
    sun, moon = sun_summary(today, lat, lon), moon_summary(now, lat, lon)
    sky = sky_marks(today, lat, lon, location["timezone"])
    payload = now_json(current, hours, days, sun, moon, updated_at, location, warnings, sky)
    return write_json(cfg, "now", payload)


def main(argv: list[str] | None = None) -> None:
    exports: list[Export] = [export_daily, export_now, export_months, export_history]
    run_cli("mriaka.export", __doc__.split("\n")[0], exports, argv)


if __name__ == "__main__":
    main()
