"""The ЦГО (CGO) blocks of the History page: the last 12 months and the warming stripes of the official Kyiv station.

Reads mart_cgo_monthly and mart_cgo_yearly (read only, through the connection that export_history.py opens) and makes
the page text and the ECharts options site/data/charts/history-months.json and history-stripes.json. ЦГО is the Central Geophysical Observatory: its monthly means
are the official record of the station, with the official 1991–2020 normal, so these blocks use it alone.
"""

from __future__ import annotations

from typing import Any

import duckdb
import polars as pl

from mriaka.charts import COLOURS, base_option
from mriaka.export_common import degrees, difference_class, near_normal, number, read_rows

MONTHS_CHART = "history-months"
STRIPES_CHART = "history-stripes"
LAST_MONTHS = 12

# The warming stripes (Ed Hawkins, showyourstripes.info): one stripe per year, coloured by its difference from the
# normal. The 8 classes of ColorBrewer RdBu, from cold to warm (www.colorbrewer2.org, Apache-2.0).
STRIPE_COLOURS = ("#2166ac", "#4393c3", "#92c5de", "#d1e5f0", "#fddbc7", "#f4a582", "#d6604d", "#b2182b")
# The colour scale goes from −SPREAD to +SPREAD standard deviations of the yearly anomalies, as on
# showyourstripes.info (2.6); a year beyond it takes the darkest colour.
STRIPE_SPREAD = 2.6
WARMEST_YEARS = 10  # the caption says since when the 10 warmest years are (fewer on a tie: warmest_years)

MONTHLY_SCHEMA = {
    "month_start": pl.Date,
    "temperature_mean_c": pl.Float64,
    "normal_temperature_mean_c": pl.Float64,
    "anomaly_temperature_mean_c": pl.Float64,
}


YEARLY_SCHEMA = {"year": pl.Int64, "anomaly_temperature_mean_c": pl.Float64, "normal_temperature_mean_c": pl.Float64}


def read_years(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    sql = f"select {', '.join(YEARLY_SCHEMA)} from mart_cgo_yearly order by year"
    return read_rows(con, sql, YEARLY_SCHEMA, [])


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
    """One bar per month: the difference of its mean from the official normal; warmer orange, colder blue. Each bar
    shows its number (above a warm bar, below a cold one), so the page needs no table of the months."""
    bars = [
        {
            "value": None if v is None else round(v, 1),
            "itemStyle": {"color": COLOURS["warm"] if (v or 0) >= 0 else COLOURS["cold"], "borderRadius": 3},
        }
        # The label is text made here: "{c}" would show −3.0 as "−3°" next to "−4.4°" (JSON has no "3.0").
        | ({"label": {"formatter": degrees(v, 1)} | ({"position": "bottom"} if v < 0 else {})} if v is not None else {})
        for v in months["anomaly_temperature_mean_c"]
    ]
    label = {"show": True, "position": "top", "color": COLOURS["sec"], "fontSize": 12}
    option = base_option(
        month_axis_labels(months["month_start"]),
        dataZoom=[],  # twelve bars: nothing to zoom
        series=[{"type": "bar", "name": "Difference from normal", "data": bars, "barMaxWidth": 18, "label": label}],
    )
    option["yAxis"] |= {"scale": False, "axisLabel": {"color": COLOURS["muted"], "formatter": "{value}°"}}
    option["tooltip"]["formatter"] = "{b}<br/>{c0}° from normal"
    return option


def months_summary(months: pl.DataFrame, normal_years: str) -> str:
    """'8 of 12 months warmer than the 1991–2020 normal'. The chart shows the rest (each bar has its number)."""
    warmer = sum(1 for a in months["anomaly_temperature_mean_c"] if a > 0 and not near_normal(a))
    return f"{warmer} of {months.height} months warmer than the {normal_years} normal"


def months_json(months: pl.DataFrame, normal_years: str) -> dict[str, Any]:
    if months.is_empty():
        return {"chart": MONTHS_CHART, "months": [], "summary": ""}
    return {
        "chart": MONTHS_CHART,
        "summary": months_summary(months, normal_years),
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


def stripe_colour(anomaly: float, scale: float, colours: tuple[str, ...] = STRIPE_COLOURS) -> str:
    """The class of `anomaly` on a scale from −scale to +scale, cut into len(colours) equal parts."""
    classes = len(colours)
    index = int((anomaly + scale) / (2 * scale) * classes)
    return colours[min(max(index, 0), classes - 1)]


def stripes_chart(
    years: pl.DataFrame,
    column: str = "anomaly_temperature_mean_c",
    colours: tuple[str, ...] = STRIPE_COLOURS,
    unit: str = "°",
    digits: int = 1,
) -> dict[str, Any]:
    """One full-height bar per year from the first to the last year, no gaps between bars; a year without a value
    (ЦГО has none for 1981 and 1991) has no bar. The tooltip reads the anomaly from a second, invisible series,
    because every bar has the same height. The rain stripes of History use it too, with their own colours."""
    anomalies = dict(zip(years["year"], years[column], strict=True))
    first, last = min(anomalies), max(anomalies)
    scale = STRIPE_SPREAD * number(years[column].std())
    labels = [str(y) for y in range(first, last + 1)]
    stripes, values = [], []
    for year in range(first, last + 1):
        anomaly = anomalies.get(year)
        colour = None if anomaly is None else stripe_colour(anomaly, scale, colours)
        stripes.append(None if colour is None else {"value": 1, "itemStyle": {"color": colour}})
        # round(x) for whole units: round(x, 0) is a float, "37.0 mm" in the tooltip.
        values.append(None if anomaly is None else round(anomaly, digits) if digits else round(anomaly))
    hidden_axis = {"type": "value", "show": False, "min": 0, "max": 1}
    option = base_option(
        labels,
        # The stripes start and end 16 px inside the card, as every chart (the card has 8 px of its own).
        grid={"left": 8, "right": 8, "top": 0, "bottom": 0, "containLabel": True},
        yAxis=[hidden_axis, {"type": "value", "show": False, "scale": True}],
        dataZoom=[],  # the whole picture is the point
        series=[
            {"type": "bar", "name": "Year", "data": stripes, "barCategoryGap": "0%", "silent": True},
            {
                "type": "line",
                "name": "Difference from normal",
                "yAxisIndex": 1,
                "data": values,
                "symbol": "none",
                "lineStyle": {"opacity": 0},
            },
        ],
    )
    # Only the first and the last year under the stripes.
    option["xAxis"]["axisLine"] = {"show": False}
    # The two years sit under the ends of the stripes, not centred on the first and last stripe (half of each would
    # stick out, and static/charts.js would then make the stripes narrower).
    option["xAxis"]["axisLabel"] |= {
        "interval": len(labels) - 2,
        "showMaxLabel": True,
        "alignMinLabel": "left",
        "alignMaxLabel": "right",
    }
    option["tooltip"]["formatter"] = f"{{b0}}: {{c1}}{unit} from normal"
    option["tooltip"]["axisPointer"] = {"type": "none"}
    return option


def warmest_years(years: pl.DataFrame, count: int) -> pl.DataFrame:
    """The `count` warmest years, but never cut through a tie: when the next year has the same (shown, rounded)
    anomaly as the last one in, the tied years all stay out. ЦГО has ties (1975, 1989 and 2008 are all +0.6°), and
    which of them is "10th" would be a guess."""
    shown = years.with_columns(pl.col("anomaly_temperature_mean_c").round(1).alias("shown"))
    ranked = shown.sort("shown", descending=True)
    if ranked.height <= count:
        return ranked
    first_out = ranked["shown"][count]
    return ranked.filter(pl.col("shown") > first_out)


def stripes_json(years: pl.DataFrame) -> dict[str, Any]:
    """'The 9 warmest years are all since 2007.' The stripes show the warmest and the coldest year themselves."""
    if years.is_empty():
        return {"chart": STRIPES_CHART, "years": 0, "summary": ""}
    top = warmest_years(years, WARMEST_YEARS)
    return {
        "chart": STRIPES_CHART,
        "first_year": int(number(years["year"].min())),
        "last_year": int(number(years["year"].max())),
        "years": years.height,
        # The official year normal, named over the stripes as the rain's normal is (one block, user 2026-12-15).
        "normal_c": round(number(years["normal_temperature_mean_c"].max()), 1),
        "summary": f"The {top.height} warmest years are all since {top['year'].min()!s}",
    }
