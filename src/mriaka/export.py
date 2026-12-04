"""Export the dbt marts to the small JSON files the site is built from.

    uv run python -m mriaka.export [--now 2026-12-04T09:17]

Reads data/mriaka.duckdb (read only) after `dbt build`, and the result of `dbt source freshness`
(dbt/target/sources.json) for the warnings; writes site/data/daily.json (7 days) and site/data/now.json (Now),
and the chart of the 7 days page (site/data/charts/7-days.json). The other pages have their own modules
(export_months.py, export_history.py), and `main` runs them all.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import duckdb
import polars as pl

from mriaka.charts import COLOURS, base_option, write_chart
from mriaka.config import load_config
from mriaka.ingest.runner import parse_now
from mriaka.ingest.storage import atomic_write
from mriaka.sun import is_daylight, sun_summary

DAYS_AHEAD = 7  # today + 7 days
# The hours of a day on the 7 days page: one cell per 3 Kyiv hours (00, 03, ... 21), so a day is 8 cells, 4 × 2 on a
# 360 px phone. Every hour would be 24 cells: too many to read on a phone.
HOUR_STEP = 3
# A wet day: at least this much rain or snow water in one model's day ("in 2 of 7 models"). The dbt var wet_day_mm.
WET_DAY_MM = 1.0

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
    "wind_speed_ms": pl.Float64,
    "weather_code": pl.Int64,
    "sources": pl.Int64,
    "temperature_sources": pl.Int64,
    "source_names": pl.String,
}

HOURS_AHEAD = 6  # the Now page: the next 6 hours
# A wet hour: at least this much rain or snow water in the models' mean. The same value as the dbt var wet_hour_mm.
WET_HOUR_MM = 0.1

NOW_SCHEMA = {
    "time_utc": pl.Datetime("us", "UTC"),
    "is_day": pl.Boolean,
    "temperature_c": pl.Float64,
    "apparent_temperature_c": pl.Float64,
    "relative_humidity_pct": pl.Float64,
    "dew_point_c": pl.Float64,
    "pressure_msl_hpa": pl.Float64,
    "pressure_change_3h_hpa": pl.Float64,
    "cloud_cover_pct": pl.Float64,
    "wind_speed_ms": pl.Float64,
    "wind_direction_deg": pl.Float64,
    "weather_code": pl.Int64,
    "sources": pl.Int64,
}

HOURLY_SCHEMA = {
    "time_utc": pl.Datetime("us", "UTC"),
    "time_kyiv": pl.Datetime("us"),
    "temperature_c": pl.Float64,
    "precipitation_mm": pl.Float64,
    "weather_code": pl.Int64,
}


def kyiv_today(now: datetime, timezone: str) -> date:
    """The local date at `now` (an aware datetime): at 23:30 UTC it is already tomorrow in Kyiv."""
    return now.astimezone(ZoneInfo(timezone)).date()


def read_daily(con: duckdb.DuckDBPyConnection, first: date, last: date) -> pl.DataFrame:
    # fetchall + an explicit schema: DuckDB's .pl() needs pyarrow, which the project does not use.
    rows = con.execute(
        f"select {', '.join(DAILY_SCHEMA)} from mart_daily where kyiv_date between ? and ? order by kyiv_date",
        [first, last],
    ).fetchall()
    return pl.DataFrame(rows, schema=DAILY_SCHEMA, orient="row")


def read_updated_at(con: duckdb.DuckDBPyConnection) -> datetime:
    """When the newest forecast was downloaded: the time the page shows as "Updated"."""
    (value,) = con.execute("select max(ingested_at) from stg_open_meteo_forecast").fetchall()[0]
    if value is None:
        raise ValueError("stg_open_meteo_forecast is empty: no forecast to show")
    return value.astimezone(UTC).replace(microsecond=0)


def read_warnings(path: Path, sources: dict[str, Any]) -> list[dict[str, str | None]]:
    """One warning per source that `dbt source freshness` did not pass, so the page can say which data is old.

    dbt writes one result per source: status "pass", "warn" (older than warn_after) or "runtime error" (the source
    could not be read). `since` = the newest download of the source, UTC; None when dbt could not read it.
    Without the file (export run without `dbt source freshness`) there are no warnings, and a note on stderr.
    """
    if not path.exists():
        print(f"export: {path} is missing (run `dbt source freshness` first); no source warnings", file=sys.stderr)
        return []
    warnings = []
    for result in json.loads(path.read_text(encoding="utf-8"))["results"]:
        if result["status"] == "pass":
            continue
        name = result["unique_id"].rsplit(".", 1)[-1]  # source.mriaka.raw.<name>
        since = result.get("max_loaded_at")
        warnings.append(
            {
                "source": sources[name]["title"] if name in sources else name,
                "since": to_utc_text(datetime.fromisoformat(since)) if since else None,
            }
        )
    return sorted(warnings, key=lambda w: w["source"])


def to_utc_text(moment: datetime) -> str:
    """'2026-12-04T09:17:03Z': UTC, whole seconds."""
    return moment.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def to_json(
    days: pl.DataFrame,
    hours: dict[date, list[dict[str, Any]]],
    updated_at: datetime,
    location: dict[str, Any],
    warnings: list[dict[str, str | None]],
) -> dict[str, Any]:
    """The 7 days page: one entry per Kyiv day, with its hours in blocks of HOUR_STEP hours (`hour_blocks`)."""
    return {
        "location": location["name"],
        "timezone": location["timezone"],
        "updated_at": to_utc_text(updated_at),
        "warnings": warnings,
        "hour_step": HOUR_STEP,
        "wet_day_mm": WET_DAY_MM,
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
                "precipitation_mm": round_or_none(row["precipitation_mm"]),
                "precipitation_sources": row["precipitation_sources"],
                "wet_sources": row["wet_sources"],
                "wind_speed_ms": round_or_none(row["wind_speed_ms"]),
                "weather_code": row["weather_code"],
                "sources": row["sources"],
                "source_names": row["source_names"].split(","),
                "hours": hours.get(row["kyiv_date"], []),
            }
            for row in days.iter_rows(named=True)
        ],
        "extremes": extremes(days),
    }


def extremes(days: pl.DataFrame) -> dict[str, dict[str, Any] | None]:
    """The warmest day, the coldest day and the day with the most rain or snow: the text summary of the chart (a
    chart is never the only place where a number is). `wettest` is None when every day is dry."""

    def pick(column: str, highest: bool) -> dict[str, Any] | None:
        known = days.filter(pl.col(column).is_not_null())
        if known.is_empty():
            return None
        row = known.sort(column, descending=highest, maintain_order=True).row(0, named=True)
        return {"date": row["kyiv_date"].isoformat(), "value": round(row[column], 1)}

    wettest = pick("precipitation_mm", highest=True)
    return {
        "warmest": pick("temperature_max_c", highest=True),
        "coldest": pick("temperature_min_c", highest=False),
        "wettest": wettest if wettest and wettest["value"] > 0 else None,
    }


def hour_blocks(
    hours: pl.DataFrame, now: datetime, latitude: float, longitude: float
) -> dict[date, list[dict[str, Any]]]:
    """The hours of each Kyiv day in blocks of HOUR_STEP Kyiv hours (00–03, 03–06, ... 21–24), for the 7 days page.

    A block shows the temperature at its first hour (the time the cell shows), the rain or snow of all its hours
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
            precipitation_mm=pl.col("precipitation_mm").sum(),
            precipitation_hours=pl.col("precipitation_mm").count(),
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
                # Polars sums no values to 0: a block without any rain value is unknown, not dry.
                "precipitation_mm": wet_amount(block["precipitation_mm"]) if block["precipitation_hours"] else None,
                "weather_code": block["weather_code"],
                "is_day": is_daylight(middle, latitude, longitude, block["day"]),
            }
        )
    return by_day


def daily_chart(days: pl.DataFrame) -> dict[str, Any]:
    """The 7 days chart: the minimum and the maximum of each day as lines, the range of the models around each line
    as a band, and the rain or snow as bars on a second y axis.

    A band is two stacked line series: an invisible line at `_low`, and the width `_high − _low` stacked on it with
    the area filled. stackStrategy "all": by default ECharts stacks a value only on values of the same sign, which
    breaks a band below 0 °C. The band series are not in the tooltip (tooltip.show false), so the tooltip shows the
    three values, not the band widths.
    """
    rows = list(days.iter_rows(named=True))
    categories = [f"{r['kyiv_date']:%a} {r['kyiv_date'].day}" for r in rows]

    def line(name: str, column: str, colour: str) -> dict[str, Any]:
        return {
            "name": name,
            "type": "line",
            "data": [round_or_none(r[column]) for r in rows],
            "itemStyle": {"color": colour},
            "lineStyle": {"color": colour, "width": 2.5},
            "symbol": "circle",
            "symbolSize": 6,
            "z": 3,
        }

    def band(column: str, colour: str) -> list[dict[str, Any]]:
        low = [round_or_none(r[f"{column}_low"]) for r in rows]
        high = [round_or_none(r[f"{column}_high"]) for r in rows]
        width = [None if lo is None or hi is None else round(hi - lo, 1) for lo, hi in zip(low, high, strict=True)]
        shared = {
            "type": "line",
            "stack": column,
            "stackStrategy": "all",
            "symbol": "none",
            "lineStyle": {"opacity": 0},
            "tooltip": {"show": False},
            "silent": True,
            "z": 1,
        }
        return [
            {**shared, "name": f"{column}_low", "data": low},
            {**shared, "name": f"{column}_range", "data": width, "areaStyle": {"color": colour, "opacity": 0.2}},
        ]

    precipitation = [round_or_none(r["precipitation_mm"]) for r in rows]
    # The bars use at most the lower half of the chart, so they do not hide the lines; the axis is at least 4 mm
    # high, so a 0.3 mm day does not look like a downpour.
    top = 2 * max(2, math.ceil(max((p for p in precipitation if p is not None), default=0)))
    muted = {"color": COLOURS["muted"]}
    return base_option(
        categories,
        grid={"left": 8, "right": 8, "top": 36, "bottom": 8, "containLabel": True},
        legend={
            "data": ["Max °C", "Min °C", "Precip. mm"],
            "top": 0,
            "itemWidth": 14,
            "itemHeight": 8,
            "textStyle": muted,
        },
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
                "axisLabel": {**muted, "formatter": "{value} mm"},
            },
        ],
        series=[
            *band("temperature_max_c", COLOURS["warm"]),
            *band("temperature_min_c", COLOURS["cold"]),
            # The tooltip lists the series in this order; `z` decides what is drawn on top.
            line("Max °C", "temperature_max_c", COLOURS["warm"]),
            line("Min °C", "temperature_min_c", COLOURS["cold"]),
            {
                "name": "Precip. mm",
                "type": "bar",
                "yAxisIndex": 1,
                "data": precipitation,
                "barWidth": "45%",
                "itemStyle": {"color": COLOURS["cold"], "opacity": 0.45, "borderRadius": [3, 3, 0, 0]},
                "z": 2,
            },
        ],
    )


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
    if days.is_empty() or days["kyiv_date"][0] != today:
        raise ValueError(f"mart_daily has no row for today ({today}): is the forecast missing?")
    warnings = read_warnings(Path(cfg["storage"]["freshness"]), cfg["sources"])
    blocks = hour_blocks(hours, now, location["latitude"], location["longitude"])
    write_chart(cfg["storage"]["site_root"], "7-days", daily_chart(days))
    return write_json(cfg, "daily", to_json(days, blocks, updated_at, location, warnings))


def write_json(cfg: dict[str, Any], name: str, payload: dict[str, Any]) -> Path:
    path = Path(cfg["storage"]["site_root"]) / "data" / f"{name}.json"
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    return atomic_write(path, lambda tmp: tmp.write_text(text + "\n", encoding="utf-8"))


def read_rows(con: duckdb.DuckDBPyConnection, sql: str, schema: dict[str, Any], params: list[Any]) -> pl.DataFrame:
    rows = con.execute(sql, params).fetchall()
    return pl.DataFrame(rows, schema=schema, orient="row")


def read_now(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    now = read_rows(con, f"select {', '.join(NOW_SCHEMA)} from mart_now", NOW_SCHEMA, [])
    if now.height != 1:
        raise ValueError(f"mart_now has {now.height} rows, not 1: is the current weather missing?")
    return now.row(0, named=True)


def read_hours(con: duckdb.DuckDBPyConnection, first: datetime, last: datetime) -> pl.DataFrame:
    """The hourly consensus from `first` to `last` (UTC, both included), oldest first."""
    sql = f"select {', '.join(HOURLY_SCHEMA)} from mart_hourly where time_utc between ? and ? order by time_utc"
    return read_rows(con, sql, HOURLY_SCHEMA, [first, last])


def round_or_none(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def wet_amount(mm: float | None) -> float | None:
    """The rain of an hour as the page shows it: below WET_HOUR_MM it is 0, so a cell never shows "0.1 mm" (a
    rounded 0.05) while the text above it says "dry"; both use the same rule."""
    if mm is None:
        return None
    return round(mm, 1) if mm >= WET_HOUR_MM else 0.0


def next_wet_hour(hours: pl.DataFrame, today: date) -> dict[str, Any] | None:
    """The first hour of the rest of today with at least WET_HOUR_MM: "snow from 18:00". None = dry until midnight.
    `hours` starts at the hour of now, so a wet first hour means "it is snowing now"."""
    wet = hours.filter((pl.col("time_kyiv").dt.date() == today) & (pl.col("precipitation_mm") >= WET_HOUR_MM))
    if wet.is_empty():
        return None
    first = wet.row(0, named=True)
    return {
        "time": to_utc_text(first["time_utc"]),
        "now": first["time_utc"] == hours["time_utc"][0],
        "weather_code": first["weather_code"],
    }


def now_json(
    now: dict[str, Any],
    hours: pl.DataFrame,
    days: pl.DataFrame,
    sun: dict[str, Any],
    daylight: list[bool],
    updated_at: datetime,
    location: dict[str, Any],
    warnings: list[dict[str, str | None]],
) -> dict[str, Any]:
    """The Now page: the weather now, the rest of today, the next HOURS_AHEAD hours, the sun and tomorrow.
    Times are UTC text; the page shows them in Kyiv time."""
    today, tomorrow = days.row(0, named=True), days.row(1, named=True)
    next_hours = hours.slice(1, HOURS_AHEAD)  # hours[0] is the hour of now
    return {
        "location": location["name"],
        "timezone": location["timezone"],
        "updated_at": to_utc_text(updated_at),
        "warnings": warnings,
        "now": {
            "time": to_utc_text(now["time_utc"]),
            "is_day": now["is_day"],
            "temperature_c": round(now["temperature_c"], 1),
            "apparent_temperature_c": round_or_none(now["apparent_temperature_c"]),
            "relative_humidity_pct": round_or_none(now["relative_humidity_pct"], 0),
            "dew_point_c": round_or_none(now["dew_point_c"]),
            "pressure_msl_hpa": round_or_none(now["pressure_msl_hpa"], 0),
            "pressure_change_3h_hpa": round_or_none(now["pressure_change_3h_hpa"]),
            "cloud_cover_pct": round_or_none(now["cloud_cover_pct"], 0),
            "wind_speed_ms": round_or_none(now["wind_speed_ms"]),
            "wind_direction_deg": round_or_none(now["wind_direction_deg"], 0),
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
                "precipitation_mm": wet_amount(row["precipitation_mm"]),
                "weather_code": row["weather_code"],
                "is_day": is_day,
            }
            for row, is_day in zip(next_hours.iter_rows(named=True), daylight, strict=True)
        ],
        "sun": {
            "sunrise": to_utc_text(sun["sunrise"]),
            "sunset": to_utc_text(sun["sunset"]),
            "next_sunrise": to_utc_text(sun["next_sunrise"]),
            "day_length_min": sun["day_length_min"],
            "day_length_change_min": sun["day_length_change_min"],
        },
        "tomorrow": {
            "date": tomorrow["kyiv_date"].isoformat(),
            "temperature_min_c": round(tomorrow["temperature_min_c"], 1),
            "temperature_max_c": round(tomorrow["temperature_max_c"], 1),
            "precipitation_mm": round_or_none(tomorrow["precipitation_mm"]),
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
        updated_at = read_updated_at(con)
    if hours.height < HOURS_AHEAD + 1 or hours["time_utc"][0] != now_hour:
        raise ValueError(f"mart_hourly has no forecast from {now_hour:%Y-%m-%d %H:%M} UTC on: is the forecast old?")
    if days.height < 2 or days["kyiv_date"][0] != today:
        raise ValueError(f"mart_daily has no rows for today and tomorrow ({today}): is the forecast missing?")
    lat, lon = location["latitude"], location["longitude"]
    daylight = [is_daylight(t, lat, lon, t.astimezone(zone).date()) for t in hours.slice(1, HOURS_AHEAD)["time_utc"]]
    warnings = read_warnings(Path(cfg["storage"]["freshness"]), cfg["sources"])
    payload = now_json(current, hours, days, sun_summary(today, lat, lon), daylight, updated_at, location, warnings)
    return write_json(cfg, "now", payload)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mriaka.export", description=__doc__.split("\n")[0])
    parser.add_argument(
        "--now", help="the time to treat as now, e.g. 2026-12-04T09:17 (no zone = UTC; default: the clock)"
    )
    args = parser.parse_args(argv)
    cfg, now = load_config(), parse_now(args.now)
    # The page modules import helpers from this module, so they are imported here, not at the top (no cycle).
    from mriaka.export_history import export_history
    from mriaka.export_months import export_months

    for export in (export_daily, export_now, export_months, export_history):
        written = export(cfg, now)
        for path in written if isinstance(written, list) else [written]:
            print(f"wrote {path}")


if __name__ == "__main__":
    main()
