"""Export the "Months" page: the 45-day outlook, week by week and the next 6 months.

    uv run python -m mriaka.export_months [--now 2026-12-04T12:20]

Reads data/mriaka.duckdb (read only): mart_extended, mart_extended_weekly, mart_seasonal.
Writes site/data/months.json (the page text and numbers, ready to show) and the ECharts option
site/data/charts/months-outlook.json.

The texts ("1.2° warmer than normal") are made here, not in the template: one place for each rule, and a test for it.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from mriaka import charts
from mriaka.charts import COLOURS
from mriaka.export_common import (
    day_label,
    degrees,
    difference_class,
    half_up,
    kyiv_today,
    near_normal,
    number,
    read_rows,
    read_warnings,
    round_or_none,
    run_cli,
    temperature_bar,
    to_utc_text,
    two_digit_temperatures,
    write_json,
)

# The sources of this page: only their freshness warnings are shown here (a late MET Norway does not matter).
MONTHS_SOURCES = ("open_meteo_ensemble", "open_meteo_seasonal_ec46", "open_meteo_seasonal_seas5")

# The ensemble models of the 45-day outlook, as the page names them (mart_extended.source_names).
MODEL_NAMES = {"ecmwf_ec46": "EC46", "ncep_gefs05": "GEFS", "gem_global_ensemble": "GEM"}

EXTENDED_SCHEMA = {
    "utc_date": pl.Date,
    "sources": pl.Int64,
    "source_names": pl.String,
    "temperature_min_c": pl.Float64,
    "temperature_min_c_low": pl.Float64,
    "temperature_max_c": pl.Float64,
    "temperature_max_c_high": pl.Float64,
    "normal_temperature_min_c": pl.Float64,
    "normal_temperature_max_c": pl.Float64,
    "anomaly_temperature_min_c": pl.Float64,
    "anomaly_temperature_max_c": pl.Float64,
}

WEEKLY_SCHEMA = {
    "week": pl.Int64,
    "week_start": pl.Date,
    "week_end": pl.Date,
    "sources_min": pl.Int64,
    "temperature_min_c": pl.Float64,
    "temperature_max_c": pl.Float64,
    "anomaly_temperature_min_c": pl.Float64,
    "anomaly_temperature_max_c": pl.Float64,
    "precipitation_mm": pl.Float64,
    "normal_precipitation_mm": pl.Float64,
}

SEASONAL_SCHEMA = {
    "month_start": pl.Date,
    "temperature_anomaly_k": pl.Float64,
    "precipitation_anomaly_mm": pl.Float64,
}


# --- Text: what the page says ------------------------------------------------------------------------------------


def difference_text(anomaly_c: float, reference: str) -> str:
    """1.24 -> '1.2° warmer than <reference>'; -0.3 -> 'near <reference>'."""
    if near_normal(anomaly_c):
        return f"near {reference}"
    word = "warmer" if anomaly_c > 0 else "colder"
    return f"{abs(anomaly_c):.1f}° {word} than {reference}"


def short_difference_text(anomaly_c: float | None, near: str = "near normal") -> str:
    """A table cell whose header says what it is compared with: 1.24 -> '+1.2°', -0.3 -> `near`."""
    if anomaly_c is None:
        return "no data"
    if near_normal(anomaly_c):
        return near
    return degrees(anomaly_c, 1, plus=True)


def week_label(start: date, end: date) -> str:
    """'4–10 Dec', or '28 Dec – 3 Jan' when the week crosses a month."""
    if start.month == end.month:
        return f"{start.day}–{end.day} {end:%b}"
    return f"{start.day} {start:%b} – {end.day} {end:%b}"


def models_text(count: int) -> str:
    return f"{count} model" if count == 1 else f"{count} models"


def rain_difference_text(anomaly_mm: float | None) -> str:
    """SEAS5 rain and snow against its own climate, mm per month: '+13 mm', '−2 mm', 'as usual'."""
    if anomaly_mm is None:
        return "no data"
    amount = half_up(anomaly_mm)
    if amount == 0:
        return "as usual"
    return f"{amount:+d} mm".replace("-", "−")


def model_spans(days: pl.DataFrame) -> list[dict[str, str]]:
    """Until which day each model reaches, longest first: GEFS and GEM end before the 45 days, EC46 does not."""
    names = days.select("utc_date", pl.col("source_names").str.split(",").alias("name")).explode("name")
    last = names.group_by("name").agg(pl.col("utc_date").max()).sort(["utc_date", "name"], descending=[True, False])
    return [
        {"model": MODEL_NAMES.get(row["name"], row["name"]), "last": row["utc_date"].isoformat()}
        for row in last.iter_rows(named=True)
    ]


def outlook_summary(days: pl.DataFrame) -> str:
    """The line under the verdict: the range of highs and lows, and the 45 days against today."""
    highs, lows = days["temperature_max_c"], days["temperature_min_c"]
    text = (
        f"Highs {degrees(number(highs.min()))} to {degrees(number(highs.max()))}, "
        f"lows {degrees(number(lows.min()))} to {degrees(number(lows.max()))}."
    )
    than_today = than_today_text(days)
    return f"{text} {than_today}." if than_today else text


def than_today_text(days: pl.DataFrame) -> str | None:
    """The mean of the 45 days against today, in whole degrees as on Now: "2° colder than today". Today = the first
    day of the same ensemble, so both sides come from the same models (user, 2026-12-08: what a reader feels, next to
    the normal; in winter it says "colder" most days, because the season gets colder: the verdict says if it is
    unusual)."""
    mean = (days["temperature_min_c"] + days["temperature_max_c"]) / 2
    today, all_days = mean[0], mean.mean()
    if today is None or all_days is None:
        return None
    change = round(number(all_days) - number(today))
    if change == 0:
        return "About the same as today"
    return f"{abs(change)}° {'warmer' if change > 0 else 'colder'} than today"


# The colour of the 45-day card, as the weather block of Now (build.ANOMALY_STEPS, design.css), but only the three
# steps of its verdict: Now cuts one day at the 10/30/70/90 % points of 30 years, and a mean of 45 days swings far
# less, so those cuts would call it usual nearly always (design round BU1, user 2026-12-08). Not against today (that
# is only the small line, than_today_text): in winter the normal itself falls (by 2.6 °C in the 45 days from
# 2026-12-08), so the colour would say "colder" on most days.
OUTLOOK_STEPS = {"usual": "step-usual", "colder": "step-colder", "warmer": "step-warmer"}


def outlook_verdict(days: pl.DataFrame) -> tuple[str, str]:
    """The big line of the 45-day card and its colour class: ("Near normal", "step-usual"), ("1.2° colder than
    normal", "step-colder"); ("", "") without a normal."""
    anomaly = ((days["anomaly_temperature_min_c"] + days["anomaly_temperature_max_c"]) / 2).mean()
    if anomaly is None:
        return "", ""
    value = number(anomaly)
    text = difference_text(value, "normal")
    step = "usual" if near_normal(value) else "warmer" if value > 0 else "colder"
    return text[0].upper() + text[1:], OUTLOOK_STEPS[step]


# --- Charts: ECharts options (charts.py) ------------------------------------------------------------------------


def one_decimal(values: pl.Series) -> list[float | None]:
    return [round_or_none(v) for v in values]


# The "how sure" strip under the 45-day chart (design round BT1, 2026-12-08). It replaced a band from the coldest to
# the warmest run: the band reached from −27 to +11 °C on one day, as the minimum of the nights and the maximum of the
# days of 103 runs, and it hid the lines. The strip shows only how far the runs spread: full colour up to
# SURE_SPREAD_C, faint from UNSURE_SPREAD_C on. The two limits are read off the live data of 2026-12-08: the spread
# is 10-15 °C in the first days and 30-40 °C after the third week.
SURE_SPREAD_C, UNSURE_SPREAD_C = 15.0, 35.0
SURE_ALPHA, UNSURE_ALPHA = 0.9, 0.12


def unsureness(spread: list[float | None]) -> list[float]:
    """0 (the runs agree) … 1 (they spread) for each day, from the spread of the runs in °C.

    The spread jumps by up to 10 °C from one day to the next, so a strip of the raw values flickers: it is the mean
    over 5 days (centred, missing days left out), and then the running maximum, because a forecast does not get
    surer further ahead: once the runs have spread, a later dip is noise."""
    peak, out = 0.0, []
    for i in range(len(spread)):
        window = [w for w in spread[max(0, i - 2) : i + 3] if w is not None]
        peak = max(peak, sum(window) / len(window) if window else 0.0)
        out.append(min(max((peak - SURE_SPREAD_C) / (UNSURE_SPREAD_C - SURE_SPREAD_C), 0.0), 1.0))
    return out


# The strip's grid: the bar and the day labels under it (containLabel puts the labels inside), and the gap to the plot.
STRIP_PX, STRIP_GAP_PX = 38, 2


def temperature_scale(days: pl.DataFrame) -> tuple[int, int, int]:
    """The y axis of the 45-day plot: (bottom, top, step) in °C around the four lines: of the steps 2, 4, 5 and 10
    with at most 6 gaps (as ECharts picks its own: about 5), the one with the shortest axis, so the least empty
    space. 4 is there for a range like −10.1 to 1.3 °C (2026-12-08): step 2 needs 7 gaps, and step 5 made the axis
    −15 to 5, almost half of the plot empty (user, 2026-12-08)."""
    columns = ["temperature_min_c", "temperature_max_c", "normal_temperature_min_c", "normal_temperature_max_c"]
    values = [v for c in columns for v in days[c] if v is not None]
    low, high = min(values), max(values)
    scales = [(math.floor(low / step) * step, math.ceil(high / step) * step, step) for step in (2, 4, 5, 10)]
    fitting = [s for s in scales if (s[1] - s[0]) / s[2] <= 6] or scales[-1:]
    # On a tie the smaller step (min keeps the first): −4 to 4 by 2, not by 4 (three labels only).
    return min(fitting, key=lambda s: s[1] - s[0])


def degree_label(value: int) -> str:
    """As the y axis writes a tick: "−10°" (the minus sign, not a hyphen)."""
    return f"{value}°".replace("-", "−")


def rgba(hex_colour: str, alpha: float) -> str:
    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{alpha:.2f})"


def outlook_chart(days: pl.DataFrame) -> dict[str, Any]:
    """45 days: the mean high (warm) and low (cold), the 1991-2020 normal (dashed, muted) and, under the plot, a strip
    that fades as the runs of the models spread. Days with one model only are marked."""
    # "07.12", not "7 Dec": six weeks of days need short labels (user, 2026-12-08).
    labels = [f"{d:%d.%m}" for d in days["utc_date"]]
    low, high = one_decimal(days["temperature_min_c_low"]), one_decimal(days["temperature_max_c_high"])
    spread = [None if lo is None or hi is None else hi - lo for lo, hi in zip(low, high, strict=True)]
    one_model = [d for d, n in zip(labels, days["sources"], strict=True) if n == 1]

    def line(name: str, values: pl.Series, colour: str, dashed: bool = False) -> dict[str, Any]:
        style = {"color": colour, "width": 1 if dashed else 2} | ({"type": "dashed"} if dashed else {})
        return {
            "type": "line",
            "name": name,
            "data": one_decimal(values),
            "symbol": "none",
            "lineStyle": style,
            "itemStyle": {"color": colour},
        }

    high_line = line("High", days["temperature_max_c"], COLOURS["warm"])
    if one_model:
        high_line["markArea"] = {
            "silent": True,
            "itemStyle": {"color": "rgba(255,255,255,0.03)"},
            "label": {"color": COLOURS["muted"], "position": "insideTop", "fontSize": 12},
            "data": [[{"name": "1 model", "xAxis": one_model[0]}, {"xAxis": one_model[-1]}]],
        }
    strip = {
        "type": "bar",
        "name": "How sure",
        "xAxisIndex": 1,
        "yAxisIndex": 1,
        "silent": True,
        "barCategoryGap": "0%",
        "data": [
            {"value": 1, "itemStyle": {"color": rgba(COLOURS["sec"], SURE_ALPHA - (SURE_ALPHA - UNSURE_ALPHA) * u)}}
            for u in unsureness(spread)
        ],
    }
    option = charts.base_option(
        labels,
        series=[
            high_line,
            line("Low", days["temperature_min_c"], COLOURS["cold"]),
            line("Normal high", days["normal_temperature_max_c"], COLOURS["muted"], dashed=True),
            line("Normal low", days["normal_temperature_min_c"], COLOURS["muted"], dashed=True),
            strip,
        ],
    )
    # Two grids on one x scale: the plot, and under it the strip with the day labels. containLabel makes room for
    # the y-axis labels in each grid apart, so the strip gets one invisible label as wide as the plot's widest: then
    # both start at the same x, and each day of the strip stands under its day of the plot. For that the plot's
    # labels must be known here, so its scale is set here and not left to ECharts.
    bottom, top, step = temperature_scale(days)
    plot_x, plot_y = option["xAxis"], option["yAxis"]
    plot_y |= {"min": bottom, "max": top, "interval": step}
    plot_y["axisLabel"]["formatter"] = "{value}°"
    widest = max((degree_label(t) for t in range(bottom, top + 1, step)), key=len)
    strip_x = {**plot_x, "gridIndex": 1, "axisLine": {"show": False}}
    plot_x["axisLabel"] = {"show": False}
    strip_y = {
        "type": "value",
        "gridIndex": 1,
        "min": 0,
        "max": 1,
        "interval": 1,
        "splitLine": {"show": False},
        "axisLabel": {"color": "transparent", "formatter": widest},
    }
    grid = option["grid"]
    strip_grid = {k: v for k, v in grid.items() if k != "top"} | {"height": STRIP_PX}
    option["grid"] = [grid | {"bottom": STRIP_PX + STRIP_GAP_PX}, strip_grid]
    option["xAxis"], option["yAxis"] = [plot_x, strip_x], [plot_y, strip_y]
    option["dataZoom"][0]["xAxisIndex"] = [0, 1]  # pinch and drag move the plot and the strip together
    # {cN} = the value of series N: the tooltip names the four lines, not the strip.
    option["tooltip"]["formatter"] = "{b}<br/>High {c0}° · normal {c2}°<br/>Low {c1}° · normal {c3}°"
    return option


# --- Read and write -------------------------------------------------------------------------------------------


def read_months_updated_at(con: duckdb.DuckDBPyConnection) -> datetime:
    """The newest download of the 45-day ensembles: the "updated" time of this page (not the hourly forecast)."""
    sql = """
        select max(ingested_at) from (
            select ingested_at from stg_open_meteo_ensemble
            union all select ingested_at from stg_open_meteo_seasonal_ec46
        )
    """
    (value,) = con.execute(sql).fetchall()[0]
    if value is None:
        raise ValueError("the ensemble sources are empty: no 45-day outlook to show")
    return value


def read_seas5_issued(con: duckdb.DuckDBPyConnection) -> datetime | None:
    (value,) = con.execute("select max(ingested_at) from mart_seasonal").fetchall()[0]
    return value


def select(schema: dict[str, Any], relation: str, where: str = "true", order: str = "") -> str:
    return f"select {', '.join(schema)} from {relation} where {where} order by {order or next(iter(schema))}"


def read_marts(con: duckdb.DuckDBPyConnection, today: date) -> dict[str, pl.DataFrame]:
    """Only what is not past: outlook days from today (Kyiv), weeks that have not ended, months from this month."""
    this_month = today.replace(day=1)
    return {
        "days": read_rows(con, select(EXTENDED_SCHEMA, "mart_extended", "utc_date >= ?"), EXTENDED_SCHEMA, [today]),
        "weeks": read_rows(con, select(WEEKLY_SCHEMA, "mart_extended_weekly", "week_end >= ?"), WEEKLY_SCHEMA, [today]),
        "seasonal": read_rows(
            con, select(SEASONAL_SCHEMA, "mart_seasonal", "month_start >= ?"), SEASONAL_SCHEMA, [this_month]
        ),
    }


def outlook_json(days: pl.DataFrame) -> dict[str, Any]:
    return {
        "first": days["utc_date"][0].isoformat(),
        "last": days["utc_date"][-1].isoformat(),
        "days": days.height,
        "range": f"{day_label(days['utc_date'][0])} – {day_label(days['utc_date'][-1])}",
        "summary": outlook_summary(days),
        **dict(zip(("verdict", "step"), outlook_verdict(days), strict=True)),
        # Until which day each model reaches: data for the JSON; the page does not show it (user, 2026-12-05).
        "models": model_spans(days),
    }


def weeks_json(weeks: pl.DataFrame) -> list[dict[str, Any]]:
    rows = []
    # The week's 1991-2020 normal, from the mart's differences: forecast minus difference, low and high apart.
    weeks = weeks.with_columns(
        (pl.col("temperature_min_c") - pl.col("anomaly_temperature_min_c")).alias("normal_min_c"),
        (pl.col("temperature_max_c") - pl.col("anomaly_temperature_max_c")).alias("normal_max_c"),
    )
    # The bars' scale: from the lowest low to the highest high of the weeks shown, the normals too, so the normal band
    # never leaves its row. .item() of a one-value frame (null when there are no weeks): Series.min() is typed as any
    # scalar.
    lows, highs = (
        pl.min_horizontal("temperature_min_c", "normal_min_c"),
        pl.max_horizontal("temperature_max_c", "normal_max_c"),
    )
    scale_low = float(weeks.select(lows.min()).item() or 0.0)
    scale_high = float(weeks.select(highs.max()).item() or 0.0)
    for w in weeks.iter_rows(named=True):
        anomaly = (w["anomaly_temperature_min_c"] + w["anomaly_temperature_max_c"]) / 2
        bar = temperature_bar(w["temperature_min_c"], w["temperature_max_c"], scale_low, scale_high)
        normal = temperature_bar(w["normal_min_c"], w["normal_max_c"], scale_low, scale_high)
        rows.append(
            {
                "start": w["week_start"].isoformat(),
                "end": w["week_end"].isoformat(),
                "label": week_label(w["week_start"], w["week_end"]),
                "temperature_min_c": round(w["temperature_min_c"], 1),
                "temperature_max_c": round(w["temperature_max_c"], 1),
                "temperature_bar": bar,
                "normal_temperature_min_c": round(w["normal_min_c"], 1),
                "normal_temperature_max_c": round(w["normal_max_c"], 1),
                "normal_bar": normal,
                "temperature_anomaly_c": round(anomaly, 1),
                "temperature_text": short_difference_text(anomaly),
                "temperature_class": difference_class(anomaly),
                "precipitation_mm": round(w["precipitation_mm"], 1),
                "normal_precipitation_mm": round(w["normal_precipitation_mm"], 1),
                "precipitation_text": f"{half_up(w['precipitation_mm'])} mm",
                "normal_precipitation_text": f"{half_up(w['normal_precipitation_mm'])}",
                "sources_min": w["sources_min"],
                # Honest about the weeks after GEFS and GEM end: the fewest models on any day of the week. The page
                # shows it on every week, quietly (user, 2026-12-05).
                "models_text": models_text(w["sources_min"]),
            }
        )
    return rows


def seasonal_json(months: pl.DataFrame, issued: datetime | None) -> dict[str, Any]:
    return {
        "issued": None if issued is None else to_utc_text(issued),
        "months": [
            {
                "month": m["month_start"].isoformat(),
                "label": f"{m['month_start']:%b %Y}",
                "temperature_anomaly_c": None
                if m["temperature_anomaly_k"] is None
                else round(m["temperature_anomaly_k"], 1),
                "temperature_text": short_difference_text(m["temperature_anomaly_k"], "as usual"),
                "temperature_class": difference_class(m["temperature_anomaly_k"]),
                # Checked 2026-12-04: Open-Meteo's SEAS5 precipitation_mean is ~50 mm for Kyiv in winter, so the
                # anomaly next to it is mm per MONTH, not per day.
                "precipitation_anomaly_mm": None
                if m["precipitation_anomaly_mm"] is None
                else round(m["precipitation_anomaly_mm"], 1),
                "precipitation_text": rain_difference_text(m["precipitation_anomaly_mm"]),
            }
            for m in months.iter_rows(named=True)
        ],
    }


def page_warnings(cfg: dict[str, Any]) -> list[dict[str, str | None]]:
    """The freshness warnings of this page's sources only."""
    names = {cfg["sources"].get(n, {}).get("title", n) for n in MONTHS_SOURCES} | set(MONTHS_SOURCES)
    return [w for w in read_warnings(Path(cfg["storage"]["freshness"]), cfg["sources"]) if w["source"] in names]


def export_months(cfg: dict[str, Any], now: datetime) -> list[Path]:
    """Write site/data/months.json and the charts of the Months page."""
    location = cfg["location"]
    today = kyiv_today(now, location["timezone"])
    with duckdb.connect(cfg["storage"]["database"], read_only=True) as con:
        marts = read_marts(con, today)
        updated_at = read_months_updated_at(con)
        issued = read_seas5_issued(con)
    days = marts["days"]
    if days.is_empty() or days["utc_date"][0] != today:
        raise ValueError(f"mart_extended has no row for today ({today}): is the ensemble forecast old?")
    payload = {
        "location": location["name"],
        "timezone": location["timezone"],
        "today": today.isoformat(),
        "updated_at": to_utc_text(updated_at),
        "warnings": page_warnings(cfg),
        "outlook": outlook_json(days),
        "weeks": weeks_json(marts["weeks"]),
        # The width of the min and max columns of the week bars, as on 7 days.
        "weeks_two_digit_temperatures": two_digit_temperatures(marts["weeks"]),
        "seasonal": seasonal_json(marts["seasonal"], issued),
    }
    site_root = cfg["storage"]["site_root"]
    written = [write_json(cfg, "months", payload), charts.write_chart(site_root, "months-outlook", outlook_chart(days))]
    return written


def main(argv: list[str] | None = None) -> None:
    run_cli("mriaka.export_months", __doc__.split("\n")[0], [export_months], argv)


if __name__ == "__main__":
    main()
