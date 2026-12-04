"""Export the dbt marts to the small JSON files the site is built from.

    uv run python -m mriaka.export [--now 2026-12-04T09:17]

Reads data/mriaka.duckdb (read only) after `dbt build`, and the result of `dbt source freshness`
(dbt/target/sources.json) for the warnings; writes site/data/daily.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import duckdb
import polars as pl

from mriaka.config import load_config
from mriaka.ingest.runner import parse_now
from mriaka.ingest.storage import atomic_write

DAYS_AHEAD = 7  # today + 7 days

# Explicit schema: the JSON must not change shape when DuckDB or Polars change a default type.
DAILY_SCHEMA = {
    "kyiv_date": pl.Date,
    "kind": pl.String,
    "temperature_min_c": pl.Float64,
    "temperature_max_c": pl.Float64,
    "precipitation_mm": pl.Float64,
    "sources": pl.Int64,
    "source_names": pl.String,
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
    days: pl.DataFrame, updated_at: datetime, location: dict[str, Any], warnings: list[dict[str, str | None]]
) -> dict[str, Any]:
    return {
        "location": location["name"],
        "timezone": location["timezone"],
        "updated_at": to_utc_text(updated_at),
        "warnings": warnings,
        "days": [
            {
                "date": row["kyiv_date"].isoformat(),
                "kind": row["kind"],
                # One decimal: what the page shows; the JSON stays small.
                "temperature_min_c": round(row["temperature_min_c"], 1),
                "temperature_max_c": round(row["temperature_max_c"], 1),
                "precipitation_mm": round(row["precipitation_mm"], 1),
                "sources": row["sources"],
                "source_names": row["source_names"].split(","),
            }
            for row in days.iter_rows(named=True)
        ],
    }


def export_daily(cfg: dict[str, Any], now: datetime) -> Path:
    """Write site/data/daily.json with today (Kyiv), the next DAYS_AHEAD days and the source warnings."""
    location = cfg["location"]
    today = kyiv_today(now, location["timezone"])
    with duckdb.connect(cfg["storage"]["database"], read_only=True) as con:
        days = read_daily(con, today, today + timedelta(days=DAYS_AHEAD))
        updated_at = read_updated_at(con)
    if days.is_empty() or days["kyiv_date"][0] != today:
        raise ValueError(f"mart_daily has no row for today ({today}): is the forecast missing?")
    warnings = read_warnings(Path(cfg["storage"]["freshness"]), cfg["sources"])
    payload = to_json(days, updated_at, location, warnings)
    path = Path(cfg["storage"]["site_root"]) / "data" / "daily.json"
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    return atomic_write(path, lambda tmp: tmp.write_text(text + "\n", encoding="utf-8"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mriaka.export", description=__doc__.split("\n")[0])
    parser.add_argument(
        "--now", help="the time to treat as now, e.g. 2026-12-04T09:17 (no zone = UTC; default: the clock)"
    )
    args = parser.parse_args(argv)
    path = export_daily(load_config(), parse_now(args.now))
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
