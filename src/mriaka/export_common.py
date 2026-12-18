"""What every export module shares: reading the marts, the dbt vars, the source warnings, writing JSON, the CLI.

The page modules (export.py: Now and its days; export_months.py; export_history.py with export_cgo.py) import from
here and never from each other, so `python -m mriaka.export` can import them all at the top. The text rules that two
pages share (degrees, "near normal") are here too: one rule, one place.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import duckdb
import polars as pl
import yaml

from mriaka.config import load_config
from mriaka.ingest.runner import parse_now
from mriaka.ingest.storage import atomic_write

DBT_PROJECT_PATH = Path("dbt/dbt_project.yml")

# Our rule: a difference from the normal below half a degree is "near normal". A 45-day or seasonal forecast is
# not more exact than that, and "0.1° colder" would read like a real signal.
NEAR_NORMAL_C = 0.5

# A page export: (config, now) -> the written file(s).
Export = Callable[[dict[str, Any], datetime], Path | list[Path]]


@cache
def dbt_var(name: str) -> Any:
    """A var of dbt_project.yml (e.g. wet_day_mm), so the pages use the same rule as the SQL, from one place."""
    with DBT_PROJECT_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)["vars"][name]


def kyiv_today(now: datetime, timezone: str) -> date:
    """The local date at `now` (an aware datetime): at 23:30 UTC it is already tomorrow in Kyiv."""
    return now.astimezone(ZoneInfo(timezone)).date()


def read_rows(con: duckdb.DuckDBPyConnection, sql: str, schema: dict[str, Any], params: list[Any]) -> pl.DataFrame:
    """Rows of `sql` as a DataFrame with an explicit schema, so the JSON never changes shape with a DuckDB or
    Polars default. fetchall, not DuckDB's .pl(): that needs pyarrow, which the project does not use."""
    rows = con.execute(sql, params).fetchall()
    return pl.DataFrame(rows, schema=schema, orient="row")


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


def round_or_none(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def whole_degrees(value: float) -> str:
    """'−3', '0', '2': a temperature in whole degrees with a real minus sign, and no '−0'."""
    text = f"{value:.0f}"
    return "0" if text == "-0" else text.replace("-", "−")


# The four colour stops of a temperature bar (Now's days, Months "Week by week"), in °C: the full blue at −5.75 °C and
# below, a lighter blue at −0.75 °C, a lighter orange at +0.75 °C (the two mix over the 1.5 °C around 0 °C), the full
# orange at +5.75 °C and above. design.css holds the colours (.temp-bar: the block's `--color-temp-*`).
BAR_STOPS_C = (-5.75, -0.75, 0.75, 5.75)


def temperature_bar(
    low: float, high: float, scale_low: float, scale_high: float, stops_c: tuple[float, ...] = BAR_STOPS_C
) -> dict[str, Any]:
    """Where one line's min … max sits on the scale of its list (the lowest min = 0 %, the highest max = 100 %): the
    left edge and the width in %, and where each colour stop (°C, BAR_STOPS_C by default) falls in % of the line's own
    bar (below 0 or above 100 when the line does not reach it; CSS continues the gradient), so a colour means the same
    °C on every line. A vertical bar (the columns of Now's days) reads `left` as its bottom."""
    span = scale_high - scale_low

    def on_scale(value: float) -> float:
        return (value - scale_low) / span * 100 if span > 0 else 0.0

    left = on_scale(low)
    width = on_scale(high) - left if span > 0 else 100.0

    def on_bar(value: float) -> float:
        if width > 0:
            return round((on_scale(value) - left) / width * 100, 1)
        return 0.0 if value <= low else 100.0

    return {"left": round(left, 1), "width": round(width, 1), "stops": [on_bar(stop) for stop in stops_c]}


def two_digit_temperatures(rows: pl.DataFrame) -> bool:
    """True when a min or max of the list shows two digits ("−12°", "10°"): its column needs 36 px instead of 28."""
    values = [*rows["temperature_min_c"], *rows["temperature_max_c"]]
    return any(len(whole_degrees(v).lstrip("−")) > 1 for v in values)


def day_label(day: date) -> str:
    """'4 Dec': a category label of a chart's x axis."""
    return f"{day.day} {day:%b}"


def write_json(cfg: dict[str, Any], name: str, payload: dict[str, Any]) -> Path:
    path = Path(cfg["storage"]["site_root"]) / "data" / f"{name}.json"
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    return atomic_write(path, lambda tmp: tmp.write_text(text + "\n", encoding="utf-8"))


def run_cli(prog: str, description: str, exports: list[Export], argv: list[str] | None = None) -> None:
    """The command line of an export module: run its page exports for `--now` and print every written file."""
    parser = argparse.ArgumentParser(prog=f"python -m {prog}", description=description)
    parser.add_argument(
        "--now", help="the time to treat as now, e.g. 2026-12-04T09:17 (no zone = UTC; default: the clock)"
    )
    args = parser.parse_args(argv)
    cfg, now = load_config(), parse_now(args.now)
    for export in exports:
        written = export(cfg, now)
        for path in written if isinstance(written, list) else [written]:
            print(f"wrote {path}")


# --- Text: numbers as the pages write them ---------------------------------------------------------------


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


def row_at(df: pl.DataFrame, index: int | None) -> dict[str, Any]:
    """The row at a `Series.arg_max()` / `arg_min()` result, by column name. Polars gives None only for an empty or
    all-null column, which the callers rule out before."""
    if index is None:
        raise ValueError("no row: the column is empty or all null")
    return df.row(index, named=True)


def number(value: object) -> float:
    """A Polars aggregate (`min`, `max`, `mean`, `std`) of a numeric column as a float. Polars types the result as any
    Python value (a date, a string ...); the columns here are numeric by their explicit schema (read_rows)."""
    if not isinstance(value, int | float):
        raise TypeError(f"expected a number, got {value!r}")
    return float(value)


def near_normal(anomaly_c: float) -> bool:
    """The shown (rounded) value decides, so "0.5° warmer" is never called "near normal"."""
    return abs(round(anomaly_c, 1)) < NEAR_NORMAL_C


def difference_class(anomaly_c: float | None) -> str:
    """The text colour of a difference: warmer orange, colder blue, near normal plain (the words say it too)."""
    if anomaly_c is None or near_normal(anomaly_c):
        return "text-sec"
    return "text-warm" if anomaly_c > 0 else "text-cold"
