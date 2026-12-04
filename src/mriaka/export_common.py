"""What every export module shares: reading the marts, the dbt vars, the source warnings, writing JSON, the CLI.

The page modules (export.py: 7 days and Now; export_months.py; export_history.py) import from here and never from
each other, so `python -m mriaka.export` can import them all at the top.
"""

from __future__ import annotations

import argparse
import json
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
