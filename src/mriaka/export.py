"""Export the dbt marts to the small JSON files the site is built from.

    uv run python -m mriaka.export [--now 2026-12-04T09:17]

Reads data/mriaka.duckdb (read only) after `dbt build`, and the result of `dbt source freshness`
(dbt/target/sources.json) for the warnings; writes site/data/daily.json (7 days) and site/data/now.json (Now),
and the chart of the 7 days page (site/data/charts/7-days.json). The other pages have their own modules
(export_months.py, export_history.py), and `main` runs them all.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import duckdb
import polars as pl

from mriaka.charts import COLOURS, base_option, write_chart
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
from mriaka.sun import is_daylight, moon_summary, sky_marks, sun_summary, sun_times

DAYS_AHEAD = 7  # today + 7 days
# The hours of a day on the 7 days page: one cell per 3 Kyiv hours (00, 03, ... 21), so a day is 8 cells, 4 × 2 on a
# 360 px phone. Every hour would be 24 cells: too many to read on a phone.
HOUR_STEP = 3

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

# The 7 days page shows the chance of rain or snow under the day's icon only from this % on (user, 2026-12-05): a
# smaller chance would only fill the list with numbers.
PROBABILITY_MIN_PCT = 15

# The colour stops (°C) of a day's bar on 7 days (sheet DM2, user 2026-12-17): the frost blue and the warm brown in
# full from ±8 °C, lighter towards 0 °C, a step at 0 °C (the colours: design.css .temp-bar).
COLUMN_STOPS_C = (-8.0, 0.0, 0.0, 8.0)

# Of the 1991-2020 normal, 7 days needs the mean and the band of a usual day (build.normal_step).
DAY_NORMAL_KEYS = ("temperature_mean_c", "mean_anomaly_p30_c", "mean_anomaly_p70_c")

HOURS_AHEAD = 6  # the Now page: the next 6 hours

NOW_SCHEMA = {
    "time_utc": pl.Datetime("us", "UTC"),
    "is_day": pl.Boolean,
    "temperature_c": pl.Float64,
    "apparent_temperature_c": pl.Float64,
    "relative_humidity_pct": pl.Float64,
    "pressure_msl_hpa": pl.Float64,
    "pressure_change_3h_hpa": pl.Float64,
    "cloud_cover_pct": pl.Float64,
    "wind_speed_ms": pl.Float64,
    "wind_direction_deg": pl.Float64,
    "uv_index": pl.Float64,
    "weather_code": pl.Int64,
    "sources": pl.Int64,
    "ingested_at": pl.Datetime("us", "UTC"),
}

NORMAL_SCHEMA = {
    "temperature_min_c": pl.Float64,
    "temperature_max_c": pl.Float64,
    "temperature_mean_c": pl.Float64,
    "mean_anomaly_p10_c": pl.Float64,
    "mean_anomaly_p30_c": pl.Float64,
    "mean_anomaly_p70_c": pl.Float64,
    "mean_anomaly_p90_c": pl.Float64,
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


def to_json(
    days: pl.DataFrame,
    hours: dict[date, list[dict[str, Any]]],
    updated_at: datetime,
    location: dict[str, Any],
    warnings: list[dict[str, str | None]],
    normals: dict[date, dict[str, float] | None],
) -> dict[str, Any]:
    """The 7 days page: one entry per Kyiv day, with its hours in blocks of HOUR_STEP hours (`hour_blocks`), its
    sunrise and sunset (the night tint of the hours, build.night_bands) and the 1991-2020 normal of its date (none
    when mart_normals has no row)."""
    # .item() of a one-value frame: Series.min() is typed as any scalar (a date too), which mypy cannot pass as float.
    week_low = float(days.select(pl.col("temperature_min_c").min()).item())
    week_high = float(days.select(pl.col("temperature_max_c").max()).item())
    suns = {d: sun_times(d, location["latitude"], location["longitude"]) for d in days["kyiv_date"]}
    return {
        "location": location["name"],
        "timezone": location["timezone"],
        "updated_at": to_utc_text(updated_at),
        "warnings": warnings,
        "hour_step": HOUR_STEP,
        "wet_day_mm": dbt_var("wet_day_mm"),  # a wet day: this much in one model's day
        "probability_min_pct": PROBABILITY_MIN_PCT,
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
                    row["temperature_min_c"], row["temperature_max_c"], week_low, week_high, COLUMN_STOPS_C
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
                "sunrise": to_utc_text(suns[row["kyiv_date"]][0]),
                "sunset": to_utc_text(suns[row["kyiv_date"]][1]),
                "hours": hours.get(row["kyiv_date"], []),
                "normal": normal_subset(normals.get(row["kyiv_date"])),
            }
            for row in days.iter_rows(named=True)
        ],
    }


def whole_percent(value: float | None) -> int | None:
    return None if value is None else round(value)


def hour_blocks(
    hours: pl.DataFrame, now: datetime, latitude: float, longitude: float
) -> dict[date, list[dict[str, Any]]]:
    """The hours of each Kyiv day in blocks of HOUR_STEP Kyiv hours (00–03, 03–06, ... 21–24), for the 7 days page.

    A block shows the temperature at its first hour (the time the cell shows) and the mean of its hours (the opened
    Tomorrow card on Now draws it in the middle of the block's column, where it belongs), the rain or snow of all its hours
    (mart_hourly: the hour that starts at `time_utc`), the most severe weather (the highest WMO code, the same rule
    as the daily code), and day or night at its middle. Blocks that ended before `now` are left out (the rest of
    today). Only hours that are in mart_hourly are used, so the last block of the forecast can be shorter.
    The blocks follow the Kyiv clock, so on the two clock-change days one block is 2 or 4 hours long and its rain
    covers exactly the clock time it shows: the last Sunday of March has no 03:00 (the block starts at 04:00 and
    has 2 hours), the last Sunday of October has 03:00 twice (the 03:00 block has 4 hours). Checked 2026-12-04.
    """
    if hours.is_empty():
        return {}
    blocks = (
        hours.with_columns(day=pl.col("time_kyiv").dt.date(), block=pl.col("time_kyiv").dt.hour() // HOUR_STEP)
        .group_by("day", "block", maintain_order=True)
        .agg(
            start=pl.col("time_utc").first(),
            end=pl.col("time_utc").last() + pl.duration(hours=1),
            temperature_c=pl.col("temperature_c").first(),
            temperature_mean_c=pl.col("temperature_c").mean(),
            precipitation_mm=pl.col("precipitation_mm").sum(),
            precipitation_hours=pl.col("precipitation_mm").count(),
            # The chance of rain or snow in the block is at least that of its likeliest hour: the max, not the mean.
            precipitation_probability_pct=pl.col("precipitation_probability_pct").max(),
            weather_code=pl.col("weather_code").max(),
        )
        .filter(pl.col("end") > now)
    )
    by_day: dict[date, list[dict[str, Any]]] = {}
    for block in blocks.iter_rows(named=True):
        middle = block["start"] + (block["end"] - block["start"]) / 2
        by_day.setdefault(block["day"], []).append(
            {
                "time": to_utc_text(block["start"]),
                "temperature_c": round(block["temperature_c"], 1),
                "temperature_mean_c": round(block["temperature_mean_c"], 1),
                # Polars sums no values to 0: a block without any rain value is unknown, not dry.
                "precipitation_mm": wet_amount(block["precipitation_mm"]) if block["precipitation_hours"] else None,
                "precipitation_probability_pct": whole_percent(block["precipitation_probability_pct"]),
                "weather_code": block["weather_code"],
                "is_day": is_daylight(middle, latitude, longitude, block["day"]),
            }
        )
    return by_day


# The 7 days chart: a day gets its number on the x axis only with at least this many hours shown (the rest of today
# after 16:00 has no room for "7" in the middle of its hours).
CHART_DAY_LABEL_MIN_HOURS = 8


def degree_colours(values: list[float]) -> str | dict[str, Any]:
    """The colour of the temperature line by degrees, as the bar of a day line: blue (`cold`) below 0 °C, orange
    (`warm`) above, white (`text`) at 0 °C, mixed between −0.75 and +0.75 °C (`BAR_STOPS_C`' inner pair).

    The site's ECharts build has no visualMap (scripts/echarts_entry.js), so this is a vertical linear gradient. Its
    box is the line's own: offset 0 at the highest value, 1 at the lowest, so the offset of a degree comes from the
    line's range. A flat line has no height for a gradient: one colour by its sign."""
    top, bottom = max(values), min(values)
    if top == bottom:
        return COLOURS["warm"] if top > 0 else COLOURS["cold"]

    def offset(degrees: float) -> float:
        return round(min(1.0, max(0.0, (top - degrees) / (top - bottom))), 4)

    stops = [
        (0.0, COLOURS["warm"]),
        (offset(0.75), COLOURS["warm"]),
        (offset(0.0), COLOURS["text"]),
        (offset(-0.75), COLOURS["cold"]),
        (1.0, COLOURS["cold"]),
    ]
    return {
        "type": "linear",
        "x": 0,
        "y": 0,
        "x2": 0,
        "y2": 1,
        "colorStops": [{"offset": at, "color": colour} for at, colour in stops],
    }


def hourly_chart(hours: pl.DataFrame, now: datetime, latitude: float, longitude: float) -> dict[str, Any]:
    """The 7 days chart (design canvas rounds AI and AL, AL2; user, 2026-12-07): every hour from the current one to
    the end of the last day, so it shows what the day lines cannot: the course of each day, the nights and when the
    rain or snow comes. The temperature line is coloured by degrees, with the range of the models as a faint band
    (an invisible line at `_low` and the width `_high − _low` stacked on it with the area filled; stackStrategy
    "all": by default ECharts stacks a value only on values of the same sign, which breaks a band below 0 °C). The
    band also keeps the y axis from narrowing to the line: without it a 2° swing looked big. The rain or snow of each
    hour as bars on a second y axis; the nights
    (sunset to sunrise, `is_daylight` at the middle of the hour) as darker areas.

    The x axis is a category axis of Kyiv hours ("Mon 7, 15:00", the tooltip's title), with no labels of its own; a
    second category axis on the same hours carries the day's number in the middle of its hours. Both are Kyiv clock
    times made here, not an ECharts time axis, which would show the browser's clock. The night areas use the hour's
    index, not its name: the last Sunday of October has 03:00 twice.
    """
    shown = hours.filter(pl.col("time_utc") + pl.duration(hours=1) > now)
    rows = list(shown.iter_rows(named=True))
    names = [f"{r['time_kyiv']:%a} {r['time_kyiv'].day}, {r['time_kyiv']:%H}:00" for r in rows]

    day_labels = [""] * len(rows)
    by_day: dict[date, list[int]] = {}
    for i, r in enumerate(rows):
        by_day.setdefault(r["time_kyiv"].date(), []).append(i)
    for day, indexes in by_day.items():
        if len(indexes) >= CHART_DAY_LABEL_MIN_HOURS:
            day_labels[indexes[len(indexes) // 2]] = str(day.day)

    nights: list[list[int]] = []
    for i, r in enumerate(rows):
        middle = r["time_utc"] + timedelta(minutes=30)
        if is_daylight(middle, latitude, longitude, r["time_kyiv"].date()):
            continue
        if nights and nights[-1][1] == i - 1:
            nights[-1][1] = i
        else:
            nights.append([i, i])

    temperature = [round_or_none(r["temperature_c"]) for r in rows]
    low = [round_or_none(r["temperature_c_low"]) for r in rows]
    high = [round_or_none(r["temperature_c_high"]) for r in rows]
    width = [None if lo is None or hi is None else round(hi - lo, 1) for lo, hi in zip(low, high, strict=True)]
    precipitation = [round_or_none(r["precipitation_mm"]) for r in rows]
    known = [t for t in temperature if t is not None]
    colour = degree_colours(known) if known else COLOURS["warm"]
    # The bars use at most the lower half of the chart, so they do not hide the line; the axis is at least 2 mm
    # high, so a 0.1 mm hour does not look like a downpour.
    top = 2 * max(1, math.ceil(max((p for p in precipitation if p is not None), default=0)))
    muted = {"color": COLOURS["muted"]}
    band = {
        "type": "line",
        "stack": "range",
        "stackStrategy": "all",
        "symbol": "none",
        "lineStyle": {"opacity": 0},
        "tooltip": {"show": False},
        "silent": True,
        "z": 1,
    }
    return base_option(
        names,
        # Pinch to zoom moves both x axes, so the day numbers stay under their hours.
        dataZoom=[{"type": "inside", "xAxisIndex": [0, 1], "zoomOnMouseWheel": False, "moveOnMouseMove": True}],
        xAxis=[
            {
                "type": "category",
                "data": names,
                "boundaryGap": False,
                "axisLine": {"lineStyle": {"color": COLOURS["line_2"]}},
                "axisTick": {"show": False},
                "axisLabel": {"show": False},
            },
            {
                "type": "category",
                "data": day_labels,
                "position": "bottom",
                "boundaryGap": False,
                "axisLine": {"show": False},
                "axisTick": {"show": False},
                "axisPointer": {"show": False},
                "axisLabel": {**muted, "interval": 0},
            },
        ],
        yAxis=[
            {
                "type": "value",
                "scale": True,
                "splitLine": {"lineStyle": {"color": COLOURS["line"]}},
                "axisLabel": {**muted, "formatter": "{value}°"},
            },
            {
                "type": "value",
                "min": 0,
                "max": top,
                "interval": top / 2,
                "splitLine": {"show": False},
                # No unit on the ticks: the legend says "precip. mm".
                "axisLabel": {**muted, "formatter": "{value}"},
            },
        ],
        series=[
            {**band, "name": "temperature_c_low", "data": low},
            {
                **band,
                "name": "temperature_c_range",
                "data": width,
                # The colour of the forecast spread on every chart (design canvas round BK, BK1, user 2026-12-08).
                "areaStyle": {"color": COLOURS["line_2"], "opacity": 0.45},
            },
            # The tooltip lists the series in this order; `z` decides what is drawn on top.
            {
                "name": "°C",
                "type": "line",
                "data": temperature,
                "symbol": "none",
                "smooth": 0.3,
                "lineStyle": {"color": colour, "width": 3},
                "itemStyle": {"color": COLOURS["warm"]},
                "markArea": {
                    "silent": True,
                    "itemStyle": {"color": COLOURS["nav"], "opacity": 0.35},
                    "data": [[{"xAxis": first}, {"xAxis": last}] for first, last in nights],
                },
                "z": 3,
            },
            {
                "name": "Precip. mm",
                "type": "bar",
                "yAxisIndex": 1,
                "data": precipitation,
                "barWidth": "80%",
                "itemStyle": {"color": COLOURS["rain"], "opacity": 0.8},
                "z": 2,
            },
        ],
    )


def normal_subset(normal: dict[str, float] | None) -> dict[str, float] | None:
    return {key: normal[key] for key in DAY_NORMAL_KEYS} if normal else None


def kyiv_midnight_utc(day: date, zone: ZoneInfo) -> datetime:
    """The start of a local day in UTC: 22:00 UTC (winter) or 21:00 UTC (summer) of the day before in Kyiv."""
    return datetime.combine(day, time(0), zone).astimezone(UTC)


def export_daily(cfg: dict[str, Any], now: datetime) -> Path:
    """Write site/data/daily.json with today (Kyiv), the next DAYS_AHEAD days, their hours and the source warnings,
    and the chart site/data/charts/7-days.json."""
    location = cfg["location"]
    zone = ZoneInfo(location["timezone"])
    today = kyiv_today(now, location["timezone"])
    last = today + timedelta(days=DAYS_AHEAD)
    first_hour, last_hour = kyiv_midnight_utc(today, zone), kyiv_midnight_utc(last + timedelta(days=1), zone)
    with duckdb.connect(cfg["storage"]["database"], read_only=True) as con:
        days = read_daily(con, today, last)
        hours = read_hours(con, first_hour, last_hour - timedelta(hours=1))
        updated_at = read_updated_at(con)
        normals = {day: read_normal(con, day) for day in days["kyiv_date"]}
    if days.is_empty() or days["kyiv_date"][0] != today:
        raise ValueError(f"mart_daily has no row for today ({today}): is the forecast missing?")
    warnings = read_warnings(Path(cfg["storage"]["freshness"]), cfg["sources"])
    blocks = hour_blocks(hours, now, location["latitude"], location["longitude"])
    chart = hourly_chart(hours, now, location["latitude"], location["longitude"])
    write_chart(cfg["storage"]["site_root"], "7-days", chart)
    return write_json(cfg, "daily", to_json(days, blocks, updated_at, location, warnings, normals))


def read_now(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    now = read_rows(con, f"select {', '.join(NOW_SCHEMA)} from mart_now", NOW_SCHEMA, [])
    if now.height != 1:
        raise ValueError(f"mart_now has {now.height} rows, not 1: is the current weather missing?")
    return now.row(0, named=True)


def read_normal(con: duckdb.DuckDBPyConnection, day: date) -> dict[str, float] | None:
    """The 1991-2020 normal of a calendar day and the spread of the daily mean around it (mart_normals); None when the
    mart has no row for it (a database without the normals: the page then shows no "than normal" line)."""
    sql = f"select {', '.join(NORMAL_SCHEMA)} from mart_normals where month = ? and day = ?"
    rows = read_rows(con, sql, NORMAL_SCHEMA, [day.month, day.day])
    return {name: round(value, 2) for name, value in rows.row(0, named=True).items()} if rows.height else None


def read_hours(con: duckdb.DuckDBPyConnection, first: datetime, last: datetime) -> pl.DataFrame:
    """The hourly consensus from `first` to `last` (UTC, both included), oldest first."""
    sql = f"select {', '.join(HOURLY_SCHEMA)} from mart_hourly where time_utc between ? and ? order by time_utc"
    return read_rows(con, sql, HOURLY_SCHEMA, [first, last])


def wet_amount(mm: float | None) -> float | None:
    """The rain of an hour as the page shows it: below the dbt var wet_hour_mm it is 0, so a cell never shows "0.1 mm" (a
    rounded 0.05) while the text above it says "dry"; both use the same rule."""
    if mm is None:
        return None
    return round(mm, 1) if mm >= dbt_var("wet_hour_mm") else 0.0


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


def now_json(
    now: dict[str, Any],
    hours: pl.DataFrame,
    days: pl.DataFrame,
    sun: dict[str, Any],
    moon: dict[str, Any],
    daylight: list[bool],
    updated_at: datetime,
    location: dict[str, Any],
    warnings: list[dict[str, str | None]],
    normal: dict[str, float] | None = None,
    sky: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The Now page: the weather now, the rest of today, the next HOURS_AHEAD hours, the sun, the moon and tomorrow.
    Times are UTC text; the page shows them in Kyiv time."""
    today, tomorrow = days.row(0, named=True), days.row(1, named=True)
    next_hours = hours.slice(1, HOURS_AHEAD)  # hours[0] is the hour of now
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
            "cloud_cover_pct": round_or_none(now["cloud_cover_pct"], 0),
            "wind_speed_ms": round_or_none(now["wind_speed_ms"]),
            "wind_direction_deg": round_or_none(now["wind_direction_deg"], 0),
            # Two decimals, as the API gives it: one decimal and then the page's whole number round twice (0.45 -> 0.5 -> 1).
            "uv_index": round_or_none(now["uv_index"], 2),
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
                # The chance of rain or snow in the hour that starts here, whole % as on 7 days.
                "precipitation_probability_pct": whole_percent(row["precipitation_probability_pct"]),
                "is_day": is_day,
            }
            for row, is_day in zip(next_hours.iter_rows(named=True), daylight, strict=True)
        ],
        "sun": {
            "sunrise": to_utc_text(sun["sunrise"]),
            "sunset": to_utc_text(sun["sunset"]),
            "next_sunrise": to_utc_text(sun["next_sunrise"]),
            "next_sunset": to_utc_text(sun["next_sunset"]),
            "day_length_min": sun["day_length_min"],
            "next_day_length_min": sun["next_day_length_min"],
            "day_length_change_s": sun["day_length_change_s"],
            "last_night_length_min": sun["last_night_length_min"],
            "night_length_min": sun["night_length_min"],
            # The points of the card's background strip (sun.sky_marks); the page interpolates between them.
            "sky": [{**m, "time": to_utc_text(m["time"])} for m in sky or []],
            # The curve of the day's length over the year and its marks (sun.year_of_days, sun.season_marks).
            "year": sun["year"],
            "year_marks": [{**m, "time": to_utc_text(m["time"])} for m in sun["year_marks"]],
        },
        # Today's normal (1991-2020) and the spread of the daily mean: the colour of the top card (build.anomaly_step).
        "normal": normal,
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
    zone = ZoneInfo(location["timezone"])
    today = kyiv_today(now, location["timezone"])
    now_hour = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    with duckdb.connect(cfg["storage"]["database"], read_only=True) as con:
        current = read_now(con)
        hours = read_hours(con, now_hour, now_hour + timedelta(hours=24))
        days = read_daily(con, today, today + timedelta(days=1))
        normal = read_normal(con, today)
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
    daylight = [is_daylight(t, lat, lon, t.astimezone(zone).date()) for t in hours.slice(1, HOURS_AHEAD)["time_utc"]]
    warnings = read_warnings(Path(cfg["storage"]["freshness"]), cfg["sources"])
    sun, moon = sun_summary(today, lat, lon), moon_summary(now, lat, lon)
    sky = sky_marks(today, lat, lon, location["timezone"])
    payload = now_json(current, hours, days, sun, moon, daylight, updated_at, location, warnings, normal, sky)
    return write_json(cfg, "now", payload)


def main(argv: list[str] | None = None) -> None:
    exports: list[Export] = [export_daily, export_now, export_months, export_history]
    run_cli("mriaka.export", __doc__.split("\n")[0], exports, argv)


if __name__ == "__main__":
    main()
