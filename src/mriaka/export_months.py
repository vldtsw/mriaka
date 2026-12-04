"""Export the "Months" page: the 45-day outlook, week by week, the next 6 months and the last 12 months of ЦГО.

    uv run python -m mriaka.export_months [--now 2026-12-04T12:20]

Reads data/mriaka.duckdb (read only): mart_extended, mart_extended_weekly, mart_seasonal, mart_cgo_monthly.
Writes site/data/months.json (the page text and numbers, ready to show) and three ECharts options:
site/data/charts/months-outlook.json, months-seasonal.json and months-cgo.json.

The texts ("1.2° warmer than normal") are made here, not in the template: one place for each rule, and a test for it.
"""

from __future__ import annotations

import argparse
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from mriaka import charts
from mriaka.charts import COLOURS
from mriaka.config import load_config
from mriaka.export import kyiv_today, read_rows, read_warnings, to_utc_text, write_json
from mriaka.ingest.runner import parse_now

# The sources of this page: only their freshness warnings are shown here (a late MET Norway does not matter).
MONTHS_SOURCES = ("open_meteo_ensemble", "open_meteo_seasonal_ec46", "open_meteo_seasonal_seas5", "cgo")

# The ensemble models of the 45-day outlook, as the page names them (mart_extended.source_names).
MODEL_NAMES = {"ecmwf_ec46": "EC46", "ncep_gefs05": "GEFS", "gem_global_ensemble": "GEM"}

# Our rule: a difference from the normal below half a degree is "near normal". A 45-day or seasonal forecast is
# not more exact than that, and "0.1° colder" would read like a real signal.
NEAR_NORMAL_C = 0.5

CGO_MONTHS = 12  # the last 12 months of the official station series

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

CGO_SCHEMA = {
    "month_start": pl.Date,
    "temperature_mean_c": pl.Float64,
    "normal_temperature_mean_c": pl.Float64,
    "anomaly_temperature_mean_c": pl.Float64,
}


# --- Text: what the page says ------------------------------------------------------------------------------------


def half_up(value: float) -> int:
    """Round to a whole number, .5 away from zero: 4.5 -> 5 (Python's round() gives 4: "banker's rounding")."""
    return int(math.copysign(math.floor(abs(value) + 0.5), value))


def degrees(value: float, digits: int = 0, plus: bool = False) -> str:
    """-4.6 -> '−5°' (a real minus, no '−0'); plus=True: 1.3 -> '+1.3°'."""
    text = str(half_up(value)) if digits == 0 else f"{value:.{digits}f}"
    if float(text) == 0:
        text = text.lstrip("-")
    elif plus and value > 0:
        text = "+" + text
    return text.replace("-", "−") + "°"


def near_normal(anomaly_c: float) -> bool:
    """The shown (rounded) value decides, so "0.5° warmer" is never called "near normal"."""
    return abs(round(anomaly_c, 1)) < NEAR_NORMAL_C


def difference_text(anomaly_c: float | None, reference: str | None = "normal", near: str = "near normal") -> str:
    """1.24 -> '1.2° warmer than normal'; -0.3 -> `near`. `reference`: what the value is compared with; None = say
    it elsewhere (a table header), and the text is only '1.2° warmer'."""
    if anomaly_c is None:
        return "no data"
    if near_normal(anomaly_c):
        return near
    word = "warmer" if anomaly_c > 0 else "colder"
    return f"{abs(anomaly_c):.1f}° {word}" + (f" than {reference}" if reference else "")


def difference_class(anomaly_c: float | None) -> str:
    """The text colour of a difference: warmer orange, colder blue, near normal plain (the words say it too)."""
    if anomaly_c is None or near_normal(anomaly_c):
        return "text-sec"
    return "text-warm" if anomaly_c > 0 else "text-cold"


def week_label(start: date, end: date) -> str:
    """'4–10 Dec', or '28 Dec – 3 Jan' when the week crosses a month."""
    if start.month == end.month:
        return f"{start.day}–{end.day} {end:%b}"
    return f"{start.day} {start:%b} – {end.day} {end:%b}"


def day_label(day: date) -> str:
    """'4 Dec': the x-axis label of the 45-day chart."""
    return f"{day.day} {day:%b}"


def models_text(count: int) -> str:
    return f"{count} model" if count == 1 else f"{count} models"


def rain_difference_text(anomaly_mm: float | None) -> str:
    """SEAS5 rain and snow against its own climate, mm per month: '13 mm more', '2 mm less', 'as usual'."""
    if anomaly_mm is None:
        return "no data"
    amount = half_up(anomaly_mm)
    if amount == 0:
        return "as usual"
    return f"{abs(amount)} mm {'more' if amount > 0 else 'less'}"


def model_spans(days: pl.DataFrame) -> list[dict[str, str]]:
    """Until which day each model reaches, longest first: GEFS and GEM end before the 45 days, EC46 does not."""
    names = days.select("utc_date", pl.col("source_names").str.split(",").alias("name")).explode("name")
    last = names.group_by("name").agg(pl.col("utc_date").max()).sort(["utc_date", "name"], descending=[True, False])
    return [
        {"model": MODEL_NAMES.get(row["name"], row["name"]), "last": row["utc_date"].isoformat()}
        for row in last.iter_rows(named=True)
    ]


def spans_text(spans: list[dict[str, str]]) -> str:
    """'GEM until 8 Jan, GEFS until 6 Jan; then EC46 alone.' (the shortest model last in the text)."""
    longest, *shorter = spans
    if not shorter:
        return f"{longest['model']} only."
    ends = ", ".join(f"{s['model']} until {day_label(date.fromisoformat(s['last']))}" for s in reversed(shorter))
    return f"{ends}; then {longest['model']} alone."


def outlook_summary(days: pl.DataFrame) -> str:
    """Two sentences for the 45 days: the range of highs and lows, and the mean difference from the normal."""
    highs, lows = days["temperature_max_c"], days["temperature_min_c"]
    anomaly = ((days["anomaly_temperature_min_c"] + days["anomaly_temperature_max_c"]) / 2).mean()
    text = (
        f"Highs {degrees(highs.min())} to {degrees(highs.max())}, lows {degrees(lows.min())} to {degrees(lows.max())}."
    )
    if anomaly is None:
        return text
    if near_normal(anomaly):
        return f"{text} On average near the 1991–2020 normal."
    return f"{text} On average {difference_text(anomaly, 'the 1991–2020 normal')}."


# --- Charts: ECharts options (charts.py) ------------------------------------------------------------------------


def one_decimal(values: pl.Series) -> list[float | None]:
    return [None if v is None else round(v, 1) for v in values]


def outlook_chart(days: pl.DataFrame) -> dict[str, Any]:
    """45 days: the mean high (warm) and low (cold), the 1991-2020 normal (dashed, muted) and a shade from the
    coldest to the warmest member of any model. Days with one model only are marked."""
    labels = [day_label(d) for d in days["utc_date"]]
    low, high = one_decimal(days["temperature_min_c_low"]), one_decimal(days["temperature_max_c_high"])
    # The shade = two stacked lines: an invisible base at the coldest member, then the width up to the warmest.
    # stackStrategy "all": the base is below 0 °C, and ECharts would otherwise stack negative and positive apart.
    width = [None if lo is None or hi is None else round(hi - lo, 1) for lo, hi in zip(low, high, strict=True)]
    shade = {"type": "line", "stack": "members", "stackStrategy": "all", "symbol": "none", "silent": True}
    one_model = [d for d, n in zip(labels, days["sources"], strict=True) if n == 1]
    band = {
        **shade,
        "name": "All model runs",
        "data": width,
        "lineStyle": {"opacity": 0},
        "areaStyle": {"color": COLOURS["line_2"], "opacity": 0.45},
    }
    if one_model:
        band["markArea"] = {
            "silent": True,
            "itemStyle": {"color": "rgba(255,255,255,0.03)"},
            "label": {"color": COLOURS["muted"], "position": "insideTop", "fontSize": 11},
            "data": [[{"name": "1 model", "xAxis": one_model[0]}, {"xAxis": one_model[-1]}]],
        }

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

    option = charts.base_option(
        labels,
        series=[
            {**shade, "name": "Coldest run", "data": low, "lineStyle": {"opacity": 0}},
            band,
            line("High", days["temperature_max_c"], COLOURS["warm"]),
            line("Low", days["temperature_min_c"], COLOURS["cold"]),
            line("Normal high", days["normal_temperature_max_c"], COLOURS["muted"], dashed=True),
            line("Normal low", days["normal_temperature_min_c"], COLOURS["muted"], dashed=True),
        ],
    )
    option["yAxis"]["axisLabel"]["formatter"] = "{value}°"
    # {cN} = the value of series N: the tooltip names only the four lines, not the two series of the shade.
    option["tooltip"]["formatter"] = "{b}<br/>High {c2}° · normal {c4}°<br/>Low {c3}° · normal {c5}°"
    return option


def bar(value: float | None, label: str, colour: str) -> dict[str, Any]:
    """One bar with its own colour and a label made in Python (a real minus, '+' above 0); below 0 the label
    goes under the bar."""
    return {
        "value": None if value is None else round(value, 1),
        "itemStyle": {"color": colour, "borderRadius": 3},
        "label": {"formatter": label, "position": "bottom" if (value or 0) < 0 else "top"},
    }


def temperature_bar(anomaly: float | None) -> dict[str, Any]:
    colour = COLOURS["warm"] if (anomaly or 0) >= 0 else COLOURS["cold"]
    return bar(anomaly, "" if anomaly is None else degrees(anomaly, 1, plus=True), colour)


def seasonal_chart(months: pl.DataFrame) -> dict[str, Any]:
    """Two small bar charts on one shared month axis: temperature (top) and rain and snow (bottom), each as the
    difference from ECMWF's climate. Warmer = orange above 0, colder = blue below; more rain = blue, less = grey."""
    labels = [f"{m:%b}" for m in months["month_start"]]
    rain = []
    for value in months["precipitation_anomaly_mm"]:
        colour = COLOURS["cold"] if (value or 0) >= 0 else COLOURS["muted"]
        text = "" if value is None else f"{half_up(value):+d}".replace("-", "−")
        rain.append(bar(value, text, colour))
    label = {"show": True, "color": COLOURS["sec"], "fontSize": 11}
    axis = {
        "type": "category",
        "data": labels,
        "axisLine": {"lineStyle": {"color": COLOURS["line_2"]}},
        "axisTick": {"show": False},
        "axisLabel": {"color": COLOURS["muted"]},
    }
    value_axis = {
        "type": "value",
        "splitLine": {"lineStyle": {"color": COLOURS["line"]}},
        "axisLabel": {"color": COLOURS["muted"]},
        "splitNumber": 2,
        # The name of each half sits above its axis (no title component: the site's ECharts build has none).
        "nameLocation": "end",
        "nameGap": 12,
        "nameTextStyle": {"color": COLOURS["sec"], "align": "left", "fontSize": 12},
    }
    return charts.base_option(
        labels,
        grid=[
            {"left": 8, "right": 8, "top": 30, "height": "32%", "containLabel": True},
            {"left": 8, "right": 8, "top": "58%", "bottom": 4, "containLabel": True},
        ],
        xAxis=[axis, {**axis, "gridIndex": 1}],
        yAxis=[
            value_axis | {"name": "Temperature, °C", "axisLabel": {"color": COLOURS["muted"], "formatter": "{value}°"}},
            {**value_axis, "gridIndex": 1, "name": "Rain and snow, mm per month"},
        ],
        dataZoom=[],  # six bars: nothing to zoom
        series=[
            {
                "type": "bar",
                "name": "Temperature",
                "data": [temperature_bar(v) for v in months["temperature_anomaly_k"]],
                "label": label,
                "barMaxWidth": 28,
            },
            {
                "type": "bar",
                "name": "Rain and snow",
                "xAxisIndex": 1,
                "yAxisIndex": 1,
                "data": rain,
                "label": label,
                "barMaxWidth": 28,
            },
        ],
    )


def month_axis_labels(months: pl.Series) -> list[str]:
    """'Dec\\n2025', 'Jan\\n2026', 'Feb', ...: the year under the first month and under each January."""
    return [f"{m:%b}\n{m.year}" if i == 0 or m.month == 1 else f"{m:%b}" for i, m in enumerate(months)]


def cgo_chart(months: pl.DataFrame) -> dict[str, Any]:
    """The last 12 months of the station: the difference of each month's mean from the official 1991-2020 normal."""
    option = charts.base_option(
        month_axis_labels(months["month_start"]),
        dataZoom=[],
        series=[
            {
                "type": "bar",
                "name": "Difference from normal",
                "data": [
                    {**temperature_bar(v), "label": {"show": False}} for v in months["anomaly_temperature_mean_c"]
                ],
                "barMaxWidth": 18,
            }
        ],
    )
    option["yAxis"] |= {"scale": False, "axisLabel": {"color": COLOURS["muted"], "formatter": "{value}°"}}
    option["tooltip"]["formatter"] = "{b}<br/>{c0}° from normal"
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
    cgo = read_rows(
        con,
        select(CGO_SCHEMA, "mart_cgo_monthly", "temperature_mean_c is not null", "month_start desc")
        + f" limit {CGO_MONTHS}",
        CGO_SCHEMA,
        [],
    )
    return {
        "days": read_rows(con, select(EXTENDED_SCHEMA, "mart_extended", "utc_date >= ?"), EXTENDED_SCHEMA, [today]),
        "weeks": read_rows(con, select(WEEKLY_SCHEMA, "mart_extended_weekly", "week_end >= ?"), WEEKLY_SCHEMA, [today]),
        "seasonal": read_rows(
            con, select(SEASONAL_SCHEMA, "mart_seasonal", "month_start >= ?"), SEASONAL_SCHEMA, [this_month]
        ),
        "cgo": cgo.sort("month_start"),
    }


def outlook_json(days: pl.DataFrame) -> dict[str, Any]:
    spans = model_spans(days)
    return {
        "first": days["utc_date"][0].isoformat(),
        "last": days["utc_date"][-1].isoformat(),
        "days": days.height,
        "range": f"{day_label(days['utc_date'][0])} – {day_label(days['utc_date'][-1])}",
        "summary": outlook_summary(days),
        "models": spans,
        "models_text": spans_text(spans),
    }


def weeks_json(weeks: pl.DataFrame, max_sources: int) -> list[dict[str, Any]]:
    rows = []
    for w in weeks.iter_rows(named=True):
        anomaly = (w["anomaly_temperature_min_c"] + w["anomaly_temperature_max_c"]) / 2
        rows.append(
            {
                "start": w["week_start"].isoformat(),
                "end": w["week_end"].isoformat(),
                "label": week_label(w["week_start"], w["week_end"]),
                "temperature_anomaly_c": round(anomaly, 1),
                "temperature_text": difference_text(anomaly),
                "temperature_class": difference_class(anomaly),
                "precipitation_mm": round(w["precipitation_mm"], 1),
                "normal_precipitation_mm": round(w["normal_precipitation_mm"], 1),
                "precipitation_text": f"rain and snow {half_up(w['precipitation_mm'])} mm"
                f" (normal {half_up(w['normal_precipitation_mm'])})",
                "sources_min": w["sources_min"],
                # Honest about the weeks after GEFS and GEM end: the fewest models on any day of the week.
                "models_text": models_text(w["sources_min"])
                if w["sources_min"] == max_sources
                else f"down to {models_text(w['sources_min'])}",
                "fewer_models": w["sources_min"] < max_sources,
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
                "temperature_text": difference_text(m["temperature_anomaly_k"], None, "as usual"),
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


def cgo_json(months: pl.DataFrame, home: str) -> dict[str, Any]:
    if months.is_empty():
        return {"home": home, "months": [], "summary": ""}
    anomalies = [a for a in months["anomaly_temperature_mean_c"] if a is not None]
    warmer = sum(1 for a in anomalies if a > 0 and not near_normal(a))
    colder = sum(1 for a in anomalies if a < 0 and not near_normal(a))
    warmest = months.row(int(months["anomaly_temperature_mean_c"].arg_max()), named=True)
    coldest = months.row(int(months["anomaly_temperature_mean_c"].arg_min()), named=True)
    near = months.height - warmer - colder
    summary = (
        f"In the last {months.height} months: {warmer} warmer than normal, {colder} colder"
        + (f", {near} near normal" if near else "")
        + ". Warmest compared with normal: "
        f"{warmest['month_start']:%b %Y} ({degrees(warmest['anomaly_temperature_mean_c'], 1, plus=True)}); coldest: "
        f"{coldest['month_start']:%b %Y} ({degrees(coldest['anomaly_temperature_mean_c'], 1, plus=True)})."
    )
    return {
        "home": home,
        "summary": summary,
        "months": [
            {
                "month": m["month_start"].isoformat(),
                "label": f"{m['month_start']:%b %Y}",
                "temperature_mean_c": round(m["temperature_mean_c"], 1),
                "normal_temperature_mean_c": round(m["normal_temperature_mean_c"], 1),
                "temperature_anomaly_c": round(m["anomaly_temperature_mean_c"], 1),
                "mean_text": degrees(m["temperature_mean_c"], 1),
                "normal_text": degrees(m["normal_temperature_mean_c"], 1),
                "difference_text": degrees(m["anomaly_temperature_mean_c"], 1, plus=True),
                "temperature_class": difference_class(m["anomaly_temperature_mean_c"]),
            }
            for m in months.iter_rows(named=True)
        ],
    }


def page_warnings(cfg: dict[str, Any]) -> list[dict[str, str | None]]:
    """The freshness warnings of this page's sources only."""
    names = {cfg["sources"].get(n, {}).get("title", n) for n in MONTHS_SOURCES} | set(MONTHS_SOURCES)
    return [w for w in read_warnings(Path(cfg["storage"]["freshness"]), cfg["sources"]) if w["source"] in names]


def export_months(cfg: dict[str, Any], now: datetime) -> list[Path]:
    """Write site/data/months.json and the three charts of the Months page."""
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
        "weeks": weeks_json(marts["weeks"], int(days["sources"].max())),
        "seasonal": seasonal_json(marts["seasonal"], issued),
        "cgo": cgo_json(marts["cgo"], cfg["providers"]["cgo"]["home"]),
    }
    site_root = cfg["storage"]["site_root"]
    written = [write_json(cfg, "months", payload), charts.write_chart(site_root, "months-outlook", outlook_chart(days))]
    if not marts["seasonal"].is_empty():
        written.append(charts.write_chart(site_root, "months-seasonal", seasonal_chart(marts["seasonal"])))
    if not marts["cgo"].is_empty():
        written.append(charts.write_chart(site_root, "months-cgo", cgo_chart(marts["cgo"])))
    return written


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mriaka.export_months", description=__doc__.split("\n")[0])
    parser.add_argument(
        "--now", help="the time to treat as now, e.g. 2026-12-04T12:20 (no zone = UTC; default: the clock)"
    )
    args = parser.parse_args(argv)
    for path in export_months(load_config(), parse_now(args.now)):
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
