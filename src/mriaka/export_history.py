"""Export the History page: this calendar day in history (its records, where today stands among all the years, and
the trend of the 15 days around it since 1881), how far each past day was from the normal, and the official monthly
series of the station (export_cgo.py).

    uv run python -m mriaka.export_history [--now 2026-12-04T12:20]

Reads data/mriaka.duckdb (read only) after `dbt build`: mart_on_this_day (the records of station 33345 and the
normal of each calendar day), mart_station_daily (the station's days, for "today among the years"),
mart_this_day_by_year (the station's mean of the days around each calendar day, per year), mart_history_daily
(every observed day with its anomaly), mart_cgo_monthly and mart_cgo_yearly. Writes site/data/history.json and the
charts site/data/charts/history-anomaly.json, history-this-day.json, history-months.json, history-stripes.json and
history-day-trend.json.
"""

from __future__ import annotations

import math
import statistics
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from mriaka import export_cgo
from mriaka.charts import COLOURS, base_option, write_chart
from mriaka.export_common import (
    day_label,
    dbt_var,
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

ANOMALY_CHART = "history-anomaly"
THIS_DAY_CHART = "history-this-day"
DAY_TREND_CHART = "history-day-trend"
# The years under the trend chart: the first and the last year at the ends of the plot, as under the warming
# stripes, and the round years every TREND_LABEL_YEARS between them, but none closer than TREND_END_YEARS to an end
# (user, 2026-12-05: "2020" centred 4 years before the end stuck out past the plot, so the plot ended 20 px from the
# card's edge, not 16).
TREND_LABEL_YEARS = 40
TREND_END_YEARS = 15
Z_95 = 1.96  # the 95 % range of the trend: ± 1.96 standard errors (the normal approximation; ~140 years per day)
CHART_DAYS = 365  # the chart shows one year of days, all of it at once (no zoom)
COLUMN_C = 1.0  # "today among the years": the width of one column of dots, in °C
PERIODS = (7, 30, 365)  # the "warmer / colder than normal" tiles, in days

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

HISTORY_SCHEMA = {
    "kyiv_date": pl.Date,
    "anomaly_temperature_min_c": pl.Float64,
    "anomaly_temperature_max_c": pl.Float64,
}

DAY_BY_YEAR_SCHEMA = {"year": pl.Int64, "temperature_min_c": pl.Float64, "temperature_max_c": pl.Float64}

THIS_DAY_BY_YEAR_SCHEMA = {"year": pl.Int64, "temperature_mean_c": pl.Float64}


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


def read_this_day_by_year(con: duckdb.DuckDBPyConnection, day: date) -> list[tuple[int, float]]:
    """(year, the station's mean temperature of the days around the calendar day of `day`), oldest first. Only the
    years before this one: this year's window reaches days that have not come yet."""
    sql = f"""
        select {", ".join(THIS_DAY_BY_YEAR_SCHEMA)} from mart_this_day_by_year
        where month = ? and day = ? and year < ?
        order by year
    """
    rows = read_rows(con, sql, THIS_DAY_BY_YEAR_SCHEMA, [day.month, day.day, day.year])
    return [(year, mean) for year, mean in rows.iter_rows()]


def read_history(con: duckdb.DuckDBPyConnection, first: date, last: date) -> pl.DataFrame:
    """The observed days from `first` to `last` (both included), oldest first, with the anomaly of the day's mean
    temperature: the middle of the min and max anomalies (the mart has no mean temperature)."""
    sql = f"select {', '.join(HISTORY_SCHEMA)} from mart_history_daily where kyiv_date between ? and ? order by 1"
    days = read_rows(con, sql, HISTORY_SCHEMA, [first, last])
    return days.with_columns(
        ((pl.col("anomaly_temperature_min_c") + pl.col("anomaly_temperature_max_c")) / 2).alias("anomaly_c")
    )


def read_today_forecast(con: duckdb.DuckDBPyConnection, today: date) -> dict[str, float | None]:
    """Today's lowest and highest temperature from mart_daily (the mean of the models, as on 7 days): the History
    page puts today on the scale between the records. None when the mart has no row for today."""
    sql = "select temperature_min_c, temperature_max_c from mart_daily where kyiv_date = ?"
    rows = con.execute(sql, [today]).fetchall()
    low, high = rows[0] if rows else (None, None)
    return {"today_min_c": low, "today_max_c": high}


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


def read_newest_day(con: duckdb.DuckDBPyConnection, today: date) -> date:
    """The newest observed day before today (Kyiv): the archives come a few days late, so it is not yesterday."""
    (newest,) = con.execute("select max(kyiv_date) from mart_history_daily where kyiv_date < ?", [today]).fetchall()[0]
    if newest is None:
        raise ValueError(f"mart_history_daily has no day before {today}: is the archive missing?")
    return newest


def signed_text(value: float, unit: str = "°") -> str:
    """+1.4°, −2.3° (a real minus sign), 0.0° (no sign, no '−0.0')."""
    text = f"{value:+.1f}"
    if text in ("+0.0", "-0.0"):
        return f"0.0{unit}"
    return text.replace("-", "−") + unit


def period_anomalies(days: pl.DataFrame, newest: date) -> list[dict[str, Any]]:
    """The mean anomaly of the last N days (N in PERIODS), each ending on the newest observed day."""
    periods = []
    for n in PERIODS:
        window = days.filter(pl.col("kyiv_date") > newest - timedelta(days=n))["anomaly_c"].drop_nulls()
        value = number(window.mean()) if window.len() else None
        periods.append(
            {
                "days": n,
                "anomaly_c": None if value is None else round(value, 1),
                "text": "–" if value is None else signed_text(value),
                "warmer": value is not None and round(value, 1) > 0,
            }
        )
    return periods


def anomaly_option(days: pl.DataFrame, first: date, last: date) -> dict[str, Any]:
    """One bar per day from `first` to `last`: warm above the normal, cold below; a missing day is a gap (null).

    One series with a colour per bar (cold only where it differs from the series colour, so the JSON stays small)
    instead of a visualMap: it needs only the bar chart in the ECharts build.
    """
    by_day = dict(zip(days["kyiv_date"], days["anomaly_c"], strict=True))
    categories: list[str] = []
    data: list[dict[str, Any] | float | None] = []
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        value = by_day.get(day)
        categories.append(day_label(day))  # one year: no label repeats
        if value is None:
            data.append(None)
        elif round(value, 1) < 0:
            data.append({"value": round(value, 1), "itemStyle": {"color": COLOURS["cold"]}})
        else:
            data.append(round(value, 1))
    option = base_option(
        categories,
        yAxis={
            "type": "value",
            "splitLine": {"lineStyle": {"color": COLOURS["line"]}},
            "axisLabel": {"color": COLOURS["muted"], "formatter": "{value}°"},
        },
        series=[
            {
                "type": "bar",
                "name": "Difference from normal",
                "data": data,
                "itemStyle": {"color": COLOURS["warm"]},
                "barCategoryGap": "20%",
            }
        ],
    )
    # The labels stay at the bottom, not on the zero line between the bars.
    option["xAxis"]["axisLine"]["onZero"] = False
    option["tooltip"]["formatter"] = "{b0}: {c0}° from normal"
    # The whole year at once (user, 2026-12-05): a bar is ~1 px wide on a phone, and the shape of the year is the
    # point; without zoom a swipe on the chart also stays a plain scroll of the page.
    option["dataZoom"] = []
    return option


def year_means(years: pl.DataFrame, today: date) -> list[tuple[int, float]]:
    """(year, mean temperature of the calendar day) of every past year with both the min and the max, oldest first.
    The mean is the middle of the two, as in read_history (the station has no daily mean). This year is left out:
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
                "name": f"{year}: {signed_text(mean)}",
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


def trend(points: list[tuple[int, float]]) -> dict[str, float] | None:
    """The least-squares line through (year, value), in °C per year, with the half-width of its 95 % range (Z_95
    standard errors of the slope). None with fewer than 3 years: no standard error then."""
    if len(points) < 3:
        return None
    years = [float(year) for year, _ in points]
    values = [value for _, value in points]
    slope, intercept = statistics.linear_regression(years, values)
    residuals = sum((value - (intercept + slope * year)) ** 2 for year, value in zip(years, values, strict=True))
    mean_year = statistics.fmean(years)
    spread = sum((year - mean_year) ** 2 for year in years)
    error = math.sqrt(residuals / (len(points) - 2) / spread)
    return {"slope": slope, "intercept": intercept, "margin": Z_95 * error}


def trend_summary(fit: dict[str, float], first_year: int) -> tuple[str, bool]:
    """One sentence on the trend, and whether it is clear: its 95 % range does not reach zero. A trend smaller than
    the noise of the years is said to be possibly chance, not hidden: the day varies by several degrees from year
    to year, and the trend is often a tenth of a degree per decade."""
    per_decade = round(10 * fit["slope"], 1)
    low, high = 10 * (fit["slope"] - fit["margin"]), 10 * (fit["slope"] + fit["margin"])
    clear = (low > 0 or high < 0) and per_decade != 0
    if not clear:
        text = (
            f"Since {first_year}: {signed_text(per_decade)} every 10 years, but the years differ so much "
            "that this can be chance."
        )
        return text, False
    word = "Warmer" if per_decade > 0 else "Colder"
    return f"{word} by {abs(per_decade):.1f}° every 10 years since {first_year}.", True


def trend_labels(first: int, last: int) -> list[str]:
    """The x-axis categories of the trend chart, one per year from `first` to `last`: the year as text where it is
    labelled, else "" (an option is JSON, so it cannot pick labels with a function). The tooltip reads the dot's own
    name ("1927: −3.4°"), not the category."""

    def shown(year: int) -> bool:
        if year in (first, last):
            return True
        return year % TREND_LABEL_YEARS == 0 and min(year - first, last - year) >= TREND_END_YEARS

    return [str(year) if shown(year) else "" for year in range(first, last + 1)]


def day_trend_option(points: list[tuple[int, float]], fit: dict[str, float] | None) -> dict[str, Any]:
    """One dot per year at the station's mean of the 15 days around this calendar day, and the trend line. A year
    without a value is a gap. The labels: trend_labels.

    Dots as in today_place_option: a line series with an invisible line (no scatter in the ECharts build). Each
    dot's name is its tooltip ("1927: −3.4°")."""
    by_year = dict(points)
    first, last = (points[0][0], points[-1][0]) if points else (0, -1)
    years = range(first, last + 1)
    dots = [
        None
        if (mean := by_year.get(year)) is None
        else {"value": round(mean, 1), "name": f"{year}: {signed_text(mean)}"}
        for year in years
    ]
    line = [None if fit is None or year < first else round(fit["intercept"] + fit["slope"] * year, 2) for year in years]
    option = base_option(
        trend_labels(first, last),
        yAxis={
            "type": "value",
            "scale": True,
            "splitLine": {"lineStyle": {"color": COLOURS["line"]}},
            "axisLabel": {"color": COLOURS["muted"], "formatter": "{value}°"},
        },
        series=[
            {
                "type": "line",
                "name": "Years",
                "data": dots,
                "lineStyle": {"width": 0},
                "symbol": "circle",
                "symbolSize": 4,
                # Every year: on a category axis ECharts hides symbols that would touch ("auto"), and with ~145
                # years on a phone it drew only every 20th dot.
                "showAllSymbol": True,
                "itemStyle": {"color": COLOURS["sec"]},
                "emphasis": {"disabled": True},
            },
            {
                "type": "line",
                "name": "Trend",
                "data": line,
                "symbol": "none",
                "silent": True,
                "lineStyle": {"color": COLOURS["warm"], "width": 2},
            },
        ],
        dataZoom=[],  # all the years at once, as every History chart
    )
    # Every category gets its label, and only the labelled years have text; the first and the last sit inside the
    # ends of the plot, not centred on them.
    option["xAxis"]["axisLabel"] |= {"interval": 0, "alignMinLabel": "left", "alignMaxLabel": "right"}
    option["tooltip"] |= {"trigger": "item", "formatter": "{b}"}
    return option


def day_trend_json(today: date, points: list[tuple[int, float]], fit: dict[str, float] | None) -> dict[str, Any]:
    """The text around the trend chart: the window of days, the years and the trend in °C per 10 years."""
    window = int(dbt_var("normal_window_days"))
    first_day, last_day = today - timedelta(days=window), today + timedelta(days=window)
    summary, clear = trend_summary(fit, points[0][0]) if fit else ("", False)
    return {
        "chart": DAY_TREND_CHART,
        "days": 2 * window + 1,
        "window": f"{first_day.day} {first_day:%b} – {last_day.day} {last_day:%b}",
        "first_year": points[0][0] if points else None,
        "last_year": points[-1][0] if points else None,
        "years": len(points),
        "per_decade_c": None if fit is None else round(10 * fit["slope"], 2),
        "low_c": None if fit is None else round(10 * (fit["slope"] - fit["margin"]), 2),
        "high_c": None if fit is None else round(10 * (fit["slope"] + fit["margin"]), 2),
        "clear": clear,
        "summary": summary,
    }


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
        "wettest": (
            None
            if row["record_precipitation_mm"] is None
            else {"value_mm": round_or_none(row["record_precipitation_mm"]), "year": row["record_precipitation_year"]}
        ),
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
    days: pl.DataFrame,
    newest: date,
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
        "anomaly": {
            "chart": ANOMALY_CHART,
            # The tiles and the chart end on the newest observed day; the page says which day that is.
            "newest_date": newest.isoformat(),
            "newest_title": f"{newest.day} {newest:%b %Y}",
            "chart_days": CHART_DAYS,
            "periods": period_anomalies(days, newest),
        },
    }


def export_history(cfg: dict[str, Any], now: datetime) -> list[Path]:
    """Write site/data/history.json and the charts; return the paths."""
    location = cfg["location"]
    today = kyiv_today(now, location["timezone"])
    with duckdb.connect(cfg["storage"]["database"], read_only=True) as con:
        on_this_day = read_on_this_day(con, today) | read_today_forecast(con, today)
        newest = read_newest_day(con, today)
        # The longest of PERIODS and CHART_DAYS: the tiles and the chart read the same days.
        span = max(*PERIODS, CHART_DAYS)
        days = read_history(con, newest - timedelta(days=span - 1), newest)
        means = year_means(read_day_by_year(con, today), today)
        around = read_this_day_by_year(con, today)
        updated_at = read_updated_at(con)
        months = export_cgo.read_last_months(con)
        years = export_cgo.read_years(con)
    warnings = read_warnings(Path(cfg["storage"]["freshness"]), cfg["sources"])
    payload = history_json(today, on_this_day, days, newest, updated_at, location, warnings)
    normal = payload["normal"]
    normal_years = f"{normal['first_year']}–{normal['last_year']}"
    payload["cgo"] = export_cgo.months_json(months, normal_years) | {"home": cfg["providers"]["cgo"]["home"]}
    payload["stripes"] = export_cgo.stripes_json(years)
    today_mean = mean_or_none(on_this_day["today_min_c"], on_this_day["today_max_c"])
    payload["on_this_day"]["place"] = place_json(means, today_mean)
    fit = trend(around)
    payload["day_trend"] = day_trend_json(today, around, fit)
    site_root = cfg["storage"]["site_root"]
    first = newest - timedelta(days=CHART_DAYS - 1)
    chart = write_chart(
        site_root, ANOMALY_CHART, anomaly_option(days.filter(pl.col("kyiv_date") >= first), first, newest)
    )
    normal_mean = mean_or_none(on_this_day["normal_temperature_min_c"], on_this_day["normal_temperature_max_c"])
    this_day = write_chart(site_root, THIS_DAY_CHART, today_place_option(means, today_mean, normal_mean))
    written = [write_json(cfg, "history", payload), chart, this_day]
    if not months.is_empty():
        written.append(write_chart(site_root, export_cgo.MONTHS_CHART, export_cgo.months_chart(months)))
    if not years.is_empty():
        written.append(write_chart(site_root, export_cgo.STRIPES_CHART, export_cgo.stripes_chart(years)))
    written.append(write_chart(site_root, DAY_TREND_CHART, day_trend_option(around, fit)))
    return written


def main(argv: list[str] | None = None) -> None:
    run_cli("mriaka.export_history", __doc__.split("\n")[0], [export_history], argv)


if __name__ == "__main__":
    main()
