"""Export the History page: this calendar day in history (its temperature records and where today stands among all
the years; its rain and snow the same way), then the climate: the official monthly series of the station
(export_cgo.py), the rain of every year, and the seasons then and now.

    uv run python -m mriaka.export_history [--now 2026-12-04T12:20]

Reads data/mriaka.duckdb (read only) after `dbt build`: mart_on_this_day (the records of station 33345 and the
normal of each calendar day), mart_station_daily (the station's days, for "today among the years"), mart_rain_daily
(the rain of every day, for the rain of this day), mart_climate_yearly (the rain of every year, the hot and ice
days), mart_cgo_monthly, mart_cgo_yearly and mart_cgo_seasonal. Writes site/data/history.json and the charts
site/data/charts/history-this-day.json, history-months.json, history-stripes.json and history-rain-stripes.json.
"""

from __future__ import annotations

import itertools
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from mriaka import export_cgo
from mriaka.charts import COLOURS, base_option, write_chart
from mriaka.export_common import (
    dbt_var,
    degrees,
    difference_class,
    kyiv_today,
    number,
    read_rows,
    read_updated_at,
    read_warnings,
    round_or_none,
    run_cli,
    to_utc_text,
    write_json,
)

THIS_DAY_CHART = "history-this-day"
RAIN_STRIPES_CHART = "history-rain-stripes"
# The rain stripes: ColorBrewer BrBG, 8 classes from dry (brown) to wet (green) (www.colorbrewer2.org, Apache-2.0),
# the twin of the RdBu of the temperature stripes.
RAIN_STRIPE_COLOURS = ("#8c510a", "#bf812d", "#dfc27d", "#f6e8c3", "#c7eae5", "#80cdc1", "#35978f", "#01665e")
# The columns of "this day in every year" for rain: under wet_day_mm, then from each of these on (mm). No "0 mm"
# column: ERA5 drizzles (dbt mart_rain_daily), so "under 1 mm" is the dry one.
RAIN_EDGES_MM = (2.0, 5.0, 10.0)
SEASONS = ("winter", "spring", "summer", "autumn")
SEASON_PERIOD_YEARS = 30  # the Seasons block compares the first 30 years with the last 30
COLUMN_C = 1.0  # "today among the years": the width of one column of dots, in °C

ON_THIS_DAY_SCHEMA = {
    "record_high_c": pl.Float64,
    "record_high_year": pl.Int64,
    "record_low_c": pl.Float64,
    "record_low_year": pl.Int64,
    "record_precipitation_mm": pl.Float64,
    "record_precipitation_year": pl.Int64,
    "first_year": pl.Int64,
    "last_year": pl.Int64,
    "years": pl.Int64,
    "normal_temperature_min_c": pl.Float64,
    "normal_temperature_max_c": pl.Float64,
    "normal_precipitation_mm": pl.Float64,
}

DAY_BY_YEAR_SCHEMA = {"year": pl.Int64, "temperature_min_c": pl.Float64, "temperature_max_c": pl.Float64}

RAIN_BY_YEAR_SCHEMA = {"year": pl.Int64, "precipitation_mm": pl.Float64}

SEASON_SCHEMA = {"season_year": pl.Int64, "season": pl.String, "temperature_mean_c": pl.Float64}

SEASON_DAYS_SCHEMA = {"year": pl.Int64, "hot_days": pl.Int64, "ice_days": pl.Int64}


def read_on_this_day(con: duckdb.DuckDBPyConnection, day: date) -> dict[str, Any]:
    """The records and the normal of the calendar day of `day`. 29 February has its own row (mart: 366 days)."""
    sql = f"select {', '.join(ON_THIS_DAY_SCHEMA)} from mart_on_this_day where month = ? and day = ?"
    rows = read_rows(con, sql, ON_THIS_DAY_SCHEMA, [day.month, day.day])
    if rows.height != 1:
        raise ValueError(f"mart_on_this_day has {rows.height} rows for {day:%d %B}, not 1")
    return rows.row(0, named=True)


def read_day_by_year(con: duckdb.DuckDBPyConnection, day: date) -> pl.DataFrame:
    """The station's lowest and highest temperature on the calendar day of `day`, one row per year, oldest first.
    The same rows as the records of mart_on_this_day; a year can have only one of the two values."""
    sql = f"""
        select {", ".join(DAY_BY_YEAR_SCHEMA)} from mart_station_daily
        where month(calendar_day) = ? and day(calendar_day) = ?
            and (temperature_min_c is not null or temperature_max_c is not null)
        order by year
    """
    return read_rows(con, sql, DAY_BY_YEAR_SCHEMA, [day.month, day.day])


def read_rain_by_year(con: duckdb.DuckDBPyConnection, day: date) -> list[tuple[int, float]]:
    """(year, rain and snow in mm) on the calendar day of `day`, oldest first; only the years before this one."""
    sql = """
        select year, precipitation_mm from mart_rain_daily
        where month(kyiv_date) = ? and day(kyiv_date) = ? and year < ?
        order by year
    """
    rows = read_rows(con, sql, RAIN_BY_YEAR_SCHEMA, [day.month, day.day, day.year])
    return [(year, mm) for year, mm in rows.iter_rows()]


def read_usual_wet_day(con: duckdb.DuckDBPyConnection, day: date) -> tuple[float, float] | None:
    """The middle half (25-75 %) of the wet days (wet_day_mm or more) within ±normal_window_days of the calendar
    day of `day`, across New Year, in the normal years: "a usual wet day" on the rain scale. None without one."""
    sql = """
        with days as (
            select precipitation_mm, abs(dayofyear(calendar_day) - dayofyear(?::date)) as apart
            from mart_rain_daily
            where year between ? and ? and precipitation_mm >= ?
        )
        select quantile_cont(precipitation_mm, 0.25), quantile_cont(precipitation_mm, 0.75)
        from days where least(apart, 366 - apart) <= ?
    """
    params = [
        date(2000, day.month, day.day),
        dbt_var("normal_first_year"),
        dbt_var("normal_last_year"),
        dbt_var("wet_day_mm"),
        dbt_var("normal_window_days"),
    ]
    row = con.execute(sql, params).fetchone()
    return None if row is None or row[0] is None else (row[0], row[1])


def read_rain_years(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    sql = "select year, precipitation_mm from mart_climate_yearly where precipitation_mm is not null order by year"
    return read_rows(con, sql, RAIN_BY_YEAR_SCHEMA, [])


def read_seasons(con: duckdb.DuckDBPyConnection) -> tuple[pl.DataFrame, pl.DataFrame]:
    """ЦГО's season means, and the station's hot and ice days of each year."""
    seasons = read_rows(con, f"select {', '.join(SEASON_SCHEMA)} from mart_cgo_seasonal", SEASON_SCHEMA, [])
    sql = f"select {', '.join(SEASON_DAYS_SCHEMA)} from mart_climate_yearly"
    return seasons, read_rows(con, sql, SEASON_DAYS_SCHEMA, [])


def read_today_forecast(con: duckdb.DuckDBPyConnection, today: date) -> dict[str, float | None]:
    """Today's lowest and highest temperature and its rain and snow from mart_daily (the mean of the models, as on
    7 days): the History page puts today on the scales of the records. None when the mart has no row for today."""
    sql = "select temperature_min_c, temperature_max_c, precipitation_mm from mart_daily where kyiv_date = ?"
    rows = con.execute(sql, [today]).fetchall()
    low, high, rain = rows[0] if rows else (None, None, None)
    return {"today_min_c": low, "today_max_c": high, "today_precipitation_mm": rain}


def scale_part(low: float | None, high: float | None, record_low: float, record_high: float) -> dict[str, float] | None:
    """Where low … high sits on the scale from the record low (0 %) to the record high (100 %): the left edge and
    the width, in %. A value beyond a record stays at the end of the scale."""
    if low is None or high is None or record_high <= record_low:
        return None

    def percent(value: float) -> float:
        share = (float(value) - float(record_low)) / (float(record_high) - float(record_low))
        return min(max(share * 100, 0.0), 100.0)

    left = percent(low)
    return {"left": round(left, 1), "width": round(max(percent(high) - left, 0.0), 1)}


def year_means(years: pl.DataFrame, today: date) -> list[tuple[int, float]]:
    """(year, mean temperature of the calendar day) of every past year with both the min and the max, oldest first.
    The mean is the middle of the two (the station has no daily mean). This year is left out:
    its value is today's forecast, which the chart shows apart."""
    return [(y, (low + high) / 2) for y, low, high in years.iter_rows() if None not in (low, high) and y < today.year]


def mean_or_none(low: float | None, high: float | None) -> float | None:
    return None if low is None or high is None else (low + high) / 2


def place_json(means: list[tuple[int, float]], today_mean: float | None) -> dict[str, Any]:
    """Where today stands among the years: the share of years with a colder day (a tie is not "colder"), in %."""
    share = None
    if means and today_mean is not None:
        share = round(100 * sum(mean < today_mean for _, mean in means) / len(means))
    return {
        "warmer_than_pct": share,
        "first_year": means[0][0] if means else None,
        "years": len(means),
    }


def today_place_option(
    means: list[tuple[int, float]], today_mean: float | None, normal_mean: float | None
) -> dict[str, Any]:
    """'Today among the years' (user's choice, 2026-12-05; it replaced a dot per year for the min and the max, which
    hid the story in noise: one day's max goes from −13.5° to +14.0° over the years, 5 Dec). A dot plot: one dot per
    year at the mean temperature of the day, in columns of COLUMN_C °C, the coldest year of a column at the bottom; a
    dot is warm above the normal and cold below it; a vertical line marks today's forecast.

    Dots without a line: a line series with an invisible line, because the site's ECharts build has line and bar charts
    only (scripts/echarts_entry.js; a scatter series would draw nothing). Each dot's name is its tooltip ("1927:
    −13.5°"): static/charts.js fills {b} with it."""
    # The columns start at the normal, not at whole degrees: then no column holds both colours, and the edge between
    # the cold and the warm dots is an edge between two columns (user, 2026-12-07: a column of −2…−1° with the normal
    # −1.3° inside had blue and orange dots, and orange below 0° looked wrong).
    origin = 0.0 if normal_mean is None else normal_mean
    heights: dict[int, int] = {}
    data = []
    for year, mean in sorted(means, key=lambda item: item[1]):
        column = math.floor((mean - origin) / COLUMN_C)
        heights[column] = heights.get(column, 0) + 1
        warm = normal_mean is None or column >= 0
        data.append(
            {
                "value": [round(origin + (column + 0.5) * COLUMN_C, 2), heights[column]],
                "name": f"{year}: {degrees(mean, 1, plus=True)}",
                "itemStyle": {"color": COLOURS["warm" if warm else "cold"]},
            }
        )
    tallest = max(heights.values(), default=1)
    values = [mean for _, mean in means] + ([] if today_mean is None else [today_mean])
    low, high = (math.floor(min(values)), math.ceil(max(values))) if values else (-1, 1)
    line: dict[str, Any] = {"data": []}
    if today_mean is not None:
        line = {
            "silent": True,
            "symbol": "none",
            "lineStyle": {"color": COLOURS["accent"], "type": "solid", "width": 2},
            "label": {"formatter": "today", "position": "end", "color": COLOURS["accent"]},
            "data": [{"xAxis": round(today_mean, 1)}],
        }
    option = base_option(
        [],
        xAxis={
            "type": "value",
            "min": low - 1,
            "max": high + 1,
            "splitLine": {"show": False},
            "axisLine": {"lineStyle": {"color": COLOURS["line_2"]}},
            "axisTick": {"show": False},
            # Not the ends: the axis starts and ends 1° beyond the data, at a number such as −18° or 12°.
            "axisLabel": {
                "color": COLOURS["muted"],
                "formatter": "{value}°",
                "showMinLabel": False,
                "showMaxLabel": False,
            },
        },
        yAxis={"type": "value", "show": False, "min": 0.4, "max": tallest + 0.6},
        series=[
            {
                "type": "line",
                "name": "Years",
                "data": data,
                "lineStyle": {"width": 0},
                "symbol": "circle",
                # The plot is ~85 px high on the h-32 block: smaller dots when a column is tall, so that they do not
                # touch (5 Dec: 17 years in the tallest column, 5 px dots; a summer day varies less).
                "symbolSize": max(3, min(7, 85 // tallest)),
                "emphasis": {"disabled": True},
                "markLine": line,
            }
        ],
        dataZoom=[],
    )
    # Room for the "today" label above the line, and no more: the label's top is the top of the chart, so the card's
    # 16 px are the gap above it, as above the top y-axis label of the other charts.
    option["grid"]["top"] = 17
    option["tooltip"] |= {"trigger": "item", "formatter": "{b}"}
    return option


def rain_column(mm: float, wet_mm: float) -> int:
    """The column of a day's rain: 0 under wet_mm, then one per edge of RAIN_EDGES_MM passed."""
    return sum(mm >= edge for edge in (wet_mm, *RAIN_EDGES_MM))


def rain_labels(wet_mm: float) -> list[str]:
    """'<1', '1–2', '2–5', '5–10', '10+'."""
    edges = [f"{edge:g}" for edge in (wet_mm, *RAIN_EDGES_MM)]
    return [f"<{edges[0]}"] + [f"{a}–{b}" for a, b in itertools.pairwise(edges)] + [f"{edges[-1]}+"]


def rain_lead(years: list[tuple[int, float]], today_mm: float | None, wet_mm: float) -> str:
    """The sentence over the columns: where today's forecast stands among the years. A dry day says how many years
    were dry too; a wet one, the share of years with less (a tie is not "less")."""
    if not years or today_mm is None:
        return ""
    first = years[0][0]
    if today_mm < wet_mm:
        dry = sum(mm < wet_mm for _, mm in years)
        return f"Under {wet_mm:g} mm today, as in {dry} of {len(years)} years since {first}"
    share = round(100 * sum(mm < today_mm for _, mm in years) / len(years))
    if share == 100:
        return f"Today's {today_mm:.1f} mm is more than in every year since {first}"
    return f"Today's {today_mm:.1f} mm is more than in {share} % of the years since {first}"


def rain_json(
    years: list[tuple[int, float]],
    record: tuple[float, int] | None,
    today_mm: float | None,
    usual: tuple[float, float] | None,
    wet_mm: float,
) -> dict[str, Any]:
    """The rain twin of On this day: the dry years, the record (the station's), a scale from 0 to the record with
    the middle half of a usual wet day and today's forecast on it, and one column per amount with its count of
    years (today's column marked). `years`: read_rain_by_year."""
    counts = [0] * (len(RAIN_EDGES_MM) + 2)
    for _, mm in years:
        counts[rain_column(mm, wet_mm)] += 1
    today_column = None if today_mm is None else rain_column(today_mm, wet_mm)
    top = max([record[0] if record else 0.0, today_mm or 0.0, usual[1] if usual else 0.0])
    tallest = max(counts, default=0) or 1
    return {
        "first_year": years[0][0] if years else None,
        "last_year": years[-1][0] if years else None,
        "years": len(years),
        "dry_years": sum(mm < wet_mm for _, mm in years),
        "wet_mm": wet_mm,
        "record": None if record is None else {"value_mm": round(record[0], 1), "year": record[1]},
        "today_mm": round_or_none(today_mm),
        "usual": None if usual is None else {"low_mm": round(usual[0]), "high_mm": round(usual[1])},
        "scale": {
            "usual": None if usual is None else scale_part(usual[0], usual[1], 0.0, top),
            "today": scale_part(today_mm, today_mm, 0.0, top),
        },
        "columns": [
            {"label": label, "years": count, "height_pct": round(100 * count / tallest), "today": i == today_column}
            for i, (label, count) in enumerate(zip(rain_labels(wet_mm), counts, strict=True))
        ],
        "lead": rain_lead(years, today_mm, wet_mm),
    }


def rain_stripes_json(years: pl.DataFrame) -> tuple[dict[str, Any], pl.DataFrame]:
    """The rain of every year against its own normal (the mean of the normal years): the text and the years with
    their difference in mm for export_cgo.stripes_chart. No stripes without a year in the normal period."""
    first, last = dbt_var("normal_first_year"), dbt_var("normal_last_year")
    normal_years = years.filter(pl.col("year").is_between(first, last))
    if normal_years.is_empty():
        return {"chart": RAIN_STRIPES_CHART, "years": 0}, years
    normal = number(normal_years["precipitation_mm"].mean())
    differences = years.with_columns((pl.col("precipitation_mm") - normal).alias("anomaly_mm"))
    text = {
        "chart": RAIN_STRIPES_CHART,
        "years": years.height,
        "first_year": int(number(years["year"].min())),
        "last_year": int(number(years["year"].max())),
        "normal_mm": round(normal),
    }
    return text, differences


def period_mean(values: pl.DataFrame, column: str, year: str, period: tuple[int, int]) -> float | None:
    inside = values.filter(pl.col(year).is_between(*period))[column].drop_nulls()
    return None if inside.is_empty() else number(inside.mean())


def seasons_json(seasons: pl.DataFrame, days: pl.DataFrame) -> dict[str, Any]:
    """Each season in its first SEASON_PERIOD_YEARS and its last ones (the years with all four seasons), and the
    change; summer adds its hot days, winter its ice days, in the same periods. The change is the difference of the
    rounded means, so "+2.7°" always matches "−4.9° → −2.2°". Nothing with fewer years than two periods."""
    counts = seasons.group_by("season_year").len().filter(pl.col("len") == len(SEASONS))
    if counts.is_empty():
        return {"seasons": []}
    first, last = int(number(counts["season_year"].min())), int(number(counts["season_year"].max()))
    if last - first + 1 < 2 * SEASON_PERIOD_YEARS:
        return {"seasons": []}
    periods = ((first, first + SEASON_PERIOD_YEARS - 1), (last - SEASON_PERIOD_YEARS + 1, last))
    names = [f"{a}–{b}" for a, b in periods]
    day_columns = {"summer": ("hot_days", "Hot days, 30° +"), "winter": ("ice_days", "Below 0° all day")}
    tiles = []
    for season in SEASONS:
        rows = seasons.filter(pl.col("season") == season)
        means = [period_mean(rows, "temperature_mean_c", "season_year", p) for p in periods]
        if None in means:
            continue
        then, now = (round(number(m), 1) for m in means)
        tile: dict[str, Any] = {
            "name": season.capitalize(),
            "change_text": degrees(now - then, 1, plus=True),
            "change_class": difference_class(now - then),
            "range_text": f"{degrees(then, 1, plus=True)} → {degrees(now, 1, plus=True)}",
            "days": None,
        }
        if season in day_columns:
            column, label = day_columns[season]
            counts_then, counts_now = (period_mean(days, column, "year", p) for p in periods)
            if counts_then is not None and counts_now is not None:
                tile["days"] = {"label": label, "text": f"{round(counts_then)} → {round(counts_now)} a year"}
        tile["change_c"] = round(now - then, 1)
        tiles.append(tile)
    changes = [tile.pop("change_c") for tile in tiles]
    if changes and min(changes) > 0:
        low, high = f"{min(changes):.1f}", f"{max(changes):.1f}"
        span = f"{low}°" if low == high else f"{low}–{high}°"
        lead = f"Every season is {span} warmer than in {names[0]}"
    else:
        lead = f"{names[1]} against {names[0]}"
    return {"periods": names, "period_years": SEASON_PERIOD_YEARS, "lead": lead, "seasons": tiles}


def day_title(day: date) -> str:
    """'4 December'."""
    return f"{day.day} {day:%B}"


def on_this_day_json(day: date, row: dict[str, Any]) -> dict[str, Any]:
    """`row`: mart_on_this_day of the day, with today's forecast (read_today_forecast) added."""
    leap_day = (day.month, day.day) == (2, 29)
    low, high = row["record_low_c"], row["record_high_c"]

    return {
        "date": day.isoformat(),
        "title": day_title(day),
        "leap_day": leap_day,
        "normal_min_c": round_or_none(row["normal_temperature_min_c"]),
        "normal_max_c": round_or_none(row["normal_temperature_max_c"]),
        "normal_precipitation_mm": round_or_none(row["normal_precipitation_mm"]),
        "record_high": {"value_c": round_or_none(row["record_high_c"]), "year": row["record_high_year"]},
        "record_low": {"value_c": round_or_none(row["record_low_c"]), "year": row["record_low_year"]},
        "first_year": row["first_year"],
        "last_year": row["last_year"],
        "years": row["years"],
        # The scale of the page: the record low at 0 %, the record high at 100 %; the normal and today on it.
        "today_min_c": round_or_none(row.get("today_min_c")),
        "today_max_c": round_or_none(row.get("today_max_c")),
        "scale": {
            "normal": scale_part(row["normal_temperature_min_c"], row["normal_temperature_max_c"], low, high),
            "today": scale_part(row.get("today_min_c"), row.get("today_max_c"), low, high),
        },
    }


def history_json(
    today: date,
    on_this_day: dict[str, Any],
    updated_at: datetime,
    location: dict[str, Any],
    warnings: list[dict[str, str | None]],
) -> dict[str, Any]:
    return {
        "location": location["name"],
        "timezone": location["timezone"],
        "updated_at": to_utc_text(updated_at),
        "warnings": warnings,
        "today": today.isoformat(),
        "normal": {
            "first_year": dbt_var("normal_first_year"),
            "last_year": dbt_var("normal_last_year"),
            "window_days": dbt_var("normal_window_days"),
        },
        "on_this_day": on_this_day_json(today, on_this_day) | {"chart": THIS_DAY_CHART},
    }


def export_history(cfg: dict[str, Any], now: datetime) -> list[Path]:
    """Write site/data/history.json and the charts; return the paths."""
    location = cfg["location"]
    today = kyiv_today(now, location["timezone"])
    with duckdb.connect(cfg["storage"]["database"], read_only=True) as con:
        on_this_day = read_on_this_day(con, today) | read_today_forecast(con, today)
        means = year_means(read_day_by_year(con, today), today)
        rain_years = read_rain_by_year(con, today)
        usual_wet_day = read_usual_wet_day(con, today)
        updated_at = read_updated_at(con)
        months = export_cgo.read_last_months(con)
        years = export_cgo.read_years(con)
        rain_by_year = read_rain_years(con)
        seasons, season_days = read_seasons(con)
    warnings = read_warnings(Path(cfg["storage"]["freshness"]), cfg["sources"])
    payload = history_json(today, on_this_day, updated_at, location, warnings)
    normal = payload["normal"]
    normal_years = f"{normal['first_year']}–{normal['last_year']}"
    payload["cgo"] = export_cgo.months_json(months, normal_years)
    payload["stripes"] = export_cgo.stripes_json(years)
    today_mean = mean_or_none(on_this_day["today_min_c"], on_this_day["today_max_c"])
    payload["on_this_day"]["place"] = place_json(means, today_mean)
    record = on_this_day["record_precipitation_mm"]
    payload["rain"] = rain_json(
        rain_years,
        None if record is None else (record, on_this_day["record_precipitation_year"]),
        on_this_day["today_precipitation_mm"],
        usual_wet_day,
        float(dbt_var("wet_day_mm")),
    )
    payload["rain_stripes"], rain_differences = rain_stripes_json(rain_by_year)
    payload["seasons"] = seasons_json(seasons, season_days)
    site_root = cfg["storage"]["site_root"]
    normal_mean = mean_or_none(on_this_day["normal_temperature_min_c"], on_this_day["normal_temperature_max_c"])
    this_day = write_chart(site_root, THIS_DAY_CHART, today_place_option(means, today_mean, normal_mean))
    written = [write_json(cfg, "history", payload), this_day]
    if not months.is_empty():
        written.append(write_chart(site_root, export_cgo.MONTHS_CHART, export_cgo.months_chart(months)))
    if not years.is_empty():
        written.append(write_chart(site_root, export_cgo.STRIPES_CHART, export_cgo.stripes_chart(years)))
    if payload["rain_stripes"]["years"]:
        rain_chart = export_cgo.stripes_chart(rain_differences, "anomaly_mm", RAIN_STRIPE_COLOURS, " mm", digits=0)
        written.append(write_chart(site_root, RAIN_STRIPES_CHART, rain_chart))
    return written


def main(argv: list[str] | None = None) -> None:
    run_cli("mriaka.export_history", __doc__.split("\n")[0], [export_history], argv)


if __name__ == "__main__":
    main()
