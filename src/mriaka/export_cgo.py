"""The ЦГО (CGO) blocks of the History page: the last 12 months, the trend and the warming stripes of the official
Kyiv station.

Reads mart_cgo_monthly, mart_cgo_yearly and mart_stripes_yearly (read only, through the connection that export_history.py opens) and makes
the page text and the ECharts options site/data/charts/history-months.json, history-trend.json and
history-stripes.json. ЦГО is the Central Geophysical Observatory: its monthly means are the official record of the
station, with the official 1991–2020 normal, so these blocks use it alone; only the stripes have older years, from NOAA.
"""

from __future__ import annotations

import statistics
from typing import Any

import duckdb
import polars as pl

from mriaka.charts import COLOURS, base_option
from mriaka.export_common import degrees, difference_class, near_normal, number, read_rows

MONTHS_CHART = "history-months"
STRIPES_CHART = "history-stripes"
TREND_CHART = "history-trend"
LAST_MONTHS = 12

# The warming stripes (Ed Hawkins, showyourstripes.info): one stripe per year, coloured by its difference from the
# normal. The 8 classes of ColorBrewer RdBu, from cold to warm (www.colorbrewer2.org, Apache-2.0).
STRIPE_COLOURS = ("#2166ac", "#4393c3", "#92c5de", "#d1e5f0", "#fddbc7", "#f4a582", "#d6604d", "#b2182b")
# The colour scale goes from −SPREAD to +SPREAD standard deviations of the yearly anomalies, as on
# showyourstripes.info (2.6); a year beyond it takes the darkest colour.
STRIPE_SPREAD = 2.6
WARMEST_YEARS = 10  # the caption says since when the 10 warmest years are (fewer on a tie: warmest_years)
# The trend block (design round CP1, user 2026-12-15): every year and the mean of the 10 years around it. Its
# sentence gives the straight trend of all the years and the one since this year: the least-squares best split of the ЦГО year means into two straight
# lines (splits 1920-2005 tried, 2026-12-15; 1976 and 1985 tie): +0.1° per 10 years before it, +0.7° since.
TREND_BREAK_YEAR = 1976
TREND_MIN_YEARS = 10  # a fitted line needs this many years with a mean; fewer, no block (the CI sample has a few)
ROLLING_YEARS = 10  # the thick line: the mean of the years y-4 … y+5
ROLLING_MIN_YEARS = 8  # … only with this many of them (ЦГО has no 1981 and 1991; the last years have no +5)

MONTHLY_SCHEMA = {
    "month_start": pl.Date,
    "temperature_mean_c": pl.Float64,
    "normal_temperature_mean_c": pl.Float64,
    "anomaly_temperature_mean_c": pl.Float64,
}


YEARLY_SCHEMA = {
    "year": pl.Int64,
    "temperature_mean_c": pl.Float64,
    "anomaly_temperature_mean_c": pl.Float64,
    "normal_temperature_mean_c": pl.Float64,
}


def read_years(con: duckdb.DuckDBPyConnection, table: str = "mart_cgo_yearly") -> pl.DataFrame:
    """ЦГО's years, for the sentence of the trend; with NOAA's before 1881, for the stripes and the trend chart:
    table="mart_stripes_yearly"."""
    sql = f"select {', '.join(YEARLY_SCHEMA)} from {table} order by year"
    return read_rows(con, sql, YEARLY_SCHEMA, [])


def read_last_months(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """The newest LAST_MONTHS months that have a mean, oldest first."""
    sql = (
        f"select {', '.join(MONTHLY_SCHEMA)} from mart_cgo_monthly where temperature_mean_c is not null"
        f" order by month_start desc limit {LAST_MONTHS}"
    )
    return read_rows(con, sql, MONTHLY_SCHEMA, []).sort("month_start")


def month_axis_labels(months: pl.Series) -> list[str]:
    """'Dec', 'Jan', ...: the month only, no year under the first one or under January (user, 2026-12-15: one label
    had a year and the others not); the block's header names the months with their years."""
    return [f"{m:%b}" for m in months]


def months_chart(months: pl.DataFrame) -> dict[str, Any]:
    """One bar per month: the difference of its mean from the official normal; warmer orange, colder blue. Each bar
    shows its number (above a warm bar, below a cold one), so the page needs no table of the months."""
    bars = [
        {
            "value": None if v is None else round(v, 1),
            "itemStyle": {"color": COLOURS["warm"] if (v or 0) >= 0 else COLOURS["cold"], "borderRadius": 3},
        }
        # The label is text made here: "{c}" would show −3.0 as "−3°" next to "−4.4°" (JSON has no "3.0"); a warmer
        # month gets its "+", as every difference from the normal on the site.
        | (
            {"label": {"formatter": degrees(v, 1, plus=True)} | ({"position": "bottom"} if v < 0 else {})}
            if v is not None
            else {}
        )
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
    axis: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """One full-height bar per year from the first to the last year (or of `axis`), no gaps between bars; a year
    without a value (1845-1853; ЦГО has none for 1981 and 1991) has no bar. The tooltip reads the anomaly from a second, invisible series,
    because every bar has the same height. The rain stripes of History use it too, with their own colours."""
    anomalies = dict(zip(years["year"], years[column], strict=True))
    first, last = axis or (min(anomalies), max(anomalies))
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


def trend_fit(years: pl.DataFrame, first: int, last: int) -> tuple[float, float] | None:
    """(slope per year, intercept) of the least-squares line of the year means from `first` to `last`; None with
    fewer than TREND_MIN_YEARS years (a missing year, as ЦГО's 1981, is left out, not taken as 0)."""
    part = years.filter(pl.col("year").is_between(first, last) & pl.col("temperature_mean_c").is_not_null())
    if part.height < TREND_MIN_YEARS:
        return None
    return statistics.linear_regression(part["year"].cast(pl.Float64).to_list(), part["temperature_mean_c"].to_list())


def per_decade(fit: tuple[float, float]) -> str:
    """'+0.7°': the change of a fitted line over 10 years."""
    return degrees(10 * fit[0], 1, plus=True)


def rolling_means(years: pl.DataFrame) -> list[float | None]:
    """The mean of the ROLLING_YEARS years around each year from the first to the last (y-4 … y+5), None with fewer
    than ROLLING_MIN_YEARS of them: a missing year is left out, not taken as 0."""
    means = {y: t for y, t in zip(years["year"], years["temperature_mean_c"], strict=True) if t is not None}
    before = (ROLLING_YEARS - 1) // 2
    out: list[float | None] = []
    for year in range(min(means), max(means) + 1):
        window = [means[y] for y in range(year - before, year - before + ROLLING_YEARS) if y in means]
        out.append(round(statistics.fmean(window), 2) if len(window) >= ROLLING_MIN_YEARS else None)
    return out


def trend_lead(years: pl.DataFrame) -> str:
    """'+0.2° every 10 years since 1881, +0.7° since 1976' (user, 2026-12-15): the straight trend of all the years,
    then the one since TREND_BREAK_YEAR, when it has its TREND_MIN_YEARS years."""
    first, last = int(number(years["year"].min())), int(number(years["year"].max()))
    whole = trend_fit(years, first, last)
    if whole is None:
        return ""
    lead = f"{per_decade(whole)} every 10 years since {first}"
    recent = trend_fit(years, TREND_BREAK_YEAR, last)
    if recent is not None and first < TREND_BREAK_YEAR:
        lead += f", {per_decade(recent)} since {TREND_BREAK_YEAR}"
    return lead


def trend_json(official: pl.DataFrame, shown: pl.DataFrame) -> dict[str, Any]:
    """The block shows with TREND_MIN_YEARS ЦГО years or more. The chart has all the `shown` years, with NOAA's before
    1881; the sentence is fitted on ЦГО's `official` ones only: one line over the gap of 1845-1853 and the cooling of
    1814-1844 would say little (+0.1° every 10 years since 1814)."""
    if official.filter(pl.col("temperature_mean_c").is_not_null()).height < TREND_MIN_YEARS:
        return {"chart": TREND_CHART, "years": 0, "lead": ""}
    return {
        "chart": TREND_CHART,
        "first_year": int(number(shown["year"].min())),
        "last_year": int(number(shown["year"].max())),
        "years": shown.height,
        "lead": trend_lead(official),
    }


def trend_chart(years: pl.DataFrame) -> dict[str, Any]:
    """A thin line of every year (a gap where a year has no mean), the thick line of rolling_means and the official
    year normal dashed."""
    means = dict(zip(years["year"], years["temperature_mean_c"], strict=True))
    span = range(min(means), max(means) + 1)
    normal = round(number(years["normal_temperature_mean_c"].max()), 1)
    option = base_option(
        [str(y) for y in span],
        dataZoom=[],
        series=[
            {
                "type": "line",
                "name": "Year",
                "data": [None if means.get(y) is None else round(means[y], 1) for y in span],
                "symbol": "none",
                "lineStyle": {"color": COLOURS["line_2"], "width": 1},
                "markLine": {
                    "silent": True,
                    "symbol": "none",
                    "lineStyle": {"color": COLOURS["muted"], "type": "dashed", "width": 1},
                    "label": {"show": False},
                    "data": [{"yAxis": normal}],
                },
            },
            {
                "type": "line",
                "name": "10-year mean",
                "data": rolling_means(years),
                "symbol": "none",
                "smooth": True,
                "lineStyle": {"color": COLOURS["warm"], "width": 3},
            },
        ],
    )
    # The first year, every 40th after it and the last.
    option["xAxis"]["axisLabel"] |= {"interval": 39, "showMaxLabel": True}
    option["yAxis"] |= {"axisLabel": {"color": COLOURS["muted"], "formatter": "{value}°"}}
    return option
