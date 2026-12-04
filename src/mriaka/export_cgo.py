"""The ЦГО (CGO) blocks of the History page: the last 12 months of the official Kyiv station series.

Reads mart_cgo_monthly (read only, through the connection that export_history.py opens) and makes the page text and
the ECharts option site/data/charts/history-months.json. ЦГО is the Central Geophysical Observatory: its monthly means
are the official record of the station, with the official 1991–2020 normal, so these blocks use it alone.
"""

from __future__ import annotations

from typing import Any

import duckdb
import polars as pl

from mriaka.charts import COLOURS, base_option
from mriaka.export_common import degrees, difference_class, near_normal, read_rows

MONTHS_CHART = "history-months"
LAST_MONTHS = 12

MONTHLY_SCHEMA = {
    "month_start": pl.Date,
    "temperature_mean_c": pl.Float64,
    "normal_temperature_mean_c": pl.Float64,
    "anomaly_temperature_mean_c": pl.Float64,
}


def read_last_months(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """The newest LAST_MONTHS months that have a mean, oldest first."""
    sql = (
        f"select {', '.join(MONTHLY_SCHEMA)} from mart_cgo_monthly where temperature_mean_c is not null"
        f" order by month_start desc limit {LAST_MONTHS}"
    )
    return read_rows(con, sql, MONTHLY_SCHEMA, []).sort("month_start")


def month_axis_labels(months: pl.Series) -> list[str]:
    """'Dec\\n2025', 'Jan\\n2026', 'Feb', ...: the year under the first month and under each January."""
    return [f"{m:%b}\n{m.year}" if i == 0 or m.month == 1 else f"{m:%b}" for i, m in enumerate(months)]


def months_chart(months: pl.DataFrame) -> dict[str, Any]:
    """One bar per month: the difference of its mean from the official normal; warmer orange, colder blue."""
    bars = [
        {
            "value": None if v is None else round(v, 1),
            "itemStyle": {"color": COLOURS["warm"] if (v or 0) >= 0 else COLOURS["cold"], "borderRadius": 3},
        }
        for v in months["anomaly_temperature_mean_c"]
    ]
    option = base_option(
        month_axis_labels(months["month_start"]),
        dataZoom=[],  # twelve bars: nothing to zoom
        series=[{"type": "bar", "name": "Difference from normal", "data": bars, "barMaxWidth": 18}],
    )
    option["yAxis"] |= {"scale": False, "axisLabel": {"color": COLOURS["muted"], "formatter": "{value}°"}}
    option["tooltip"]["formatter"] = "{b}<br/>{c0}° from normal"
    return option


def months_summary(months: pl.DataFrame) -> str:
    """'8 warmer than normal, 4 colder. Warmest: Mar 2026 (+4.2°); coldest: Jan 2026 (−4.4°).'"""
    anomalies = months["anomaly_temperature_mean_c"]
    warmer = sum(1 for a in anomalies if a > 0 and not near_normal(a))
    colder = sum(1 for a in anomalies if a < 0 and not near_normal(a))
    near = months.height - warmer - colder
    warmest = months.row(int(anomalies.arg_max()), named=True)
    coldest = months.row(int(anomalies.arg_min()), named=True)
    return (
        f"{warmer} warmer than normal, {colder} colder"
        + (f", {near} near normal" if near else "")
        + f". Warmest: {warmest['month_start']:%b %Y} ({degrees(warmest['anomaly_temperature_mean_c'], 1, plus=True)});"
        f" coldest: {coldest['month_start']:%b %Y} ({degrees(coldest['anomaly_temperature_mean_c'], 1, plus=True)})."
    )


def months_json(months: pl.DataFrame) -> dict[str, Any]:
    if months.is_empty():
        return {"chart": MONTHS_CHART, "months": [], "summary": ""}
    return {
        "chart": MONTHS_CHART,
        "summary": months_summary(months),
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
