"""Open-Meteo Archive (ERA5): hourly reanalysis for Kyiv, 1940..today - lag_days.

Settings: config.toml [sources.open_meteo_archive] and its provider, [providers.open_meteo].
"""

from __future__ import annotations

import time
from datetime import UTC, date, datetime, timedelta
from datetime import time as dtime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest import open_meteo as om
from mriaka.ingest.http import get, make_client
from mriaka.ingest.storage import replace_window, write_partition

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "open_meteo_archive"

# The daily refresh downloads the last REFRESH_DAYS again, to pick up late data and corrections
# (ERA5T -> ERA5). How late the corrections come is not checked yet.
REFRESH_DAYS = 30

schema = om.schema  # time, one column per hourly variable, lineage columns


def fetch(client: httpx.Client, cfg: dict[str, Any], start: date, end: date) -> httpx.Response:
    """Download hourly data for [start, end] (both inclusive) and return the response.

    The caller reads the JSON with response.json() and the cost with the X-RateLimit-Cost header.
    """
    src = cfg["sources"][NAME]
    params = om.base_params(cfg) | {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "hourly": ",".join(src["hourly"]),
        "models": src["model"],
    }
    provider = cfg["providers"][src["provider"]]
    return get(client, src["url"], params, max_retries=provider["max_retries"])


def to_frame(payload: dict[str, Any], cfg: dict[str, Any], ingested_at: datetime | None = None) -> pl.DataFrame:
    """Turn the JSON payload into a DataFrame with the explicit schema; one row per hour.

    Data quality: an hour where every variable is null is not data (era5_land before 1950 returns
    HTTP 200 with only nulls). Such rows are dropped, and a payload with no data at all fails.
    """
    src = cfg["sources"][NAME]
    variables = src["hourly"]
    hourly = payload["hourly"]
    om.check_utc(payload, NAME)
    if list(hourly) != ["time", *variables]:
        raise ValueError(f"{NAME}: the API returned columns {list(hourly)}, expected {['time', *variables]}")

    types = schema(variables)
    df = (
        pl.DataFrame(hourly)
        .select(
            pl.col("time").str.to_datetime("%Y-%m-%dT%H:%M", time_zone="UTC"),
            *[pl.col(v).cast(types[v]) for v in variables],
        )
        .filter(~pl.all_horizontal(pl.col(variables).is_null()))
        .with_columns(**om.lineage(NAME, src["model"], payload, ingested_at or datetime.now(UTC)))
    )
    if df.is_empty():
        raise ValueError(f"{NAME}: no data in {hourly['time'][:1]}..{hourly['time'][-1:]} (every value is null)")
    if df.schema != pl.Schema(schema(variables)):
        raise ValueError(f"{NAME}: schema {df.schema} does not match the expected schema")
    return df


def last_available_day(cfg: dict[str, Any], today: date | None = None) -> date:
    """The archive is lag_days behind: the last full day it has."""
    today = today or datetime.now(UTC).date()
    return date.fromordinal(today.toordinal() - cfg["sources"][NAME]["lag_days"])


def backfill(cfg: dict[str, Any], first_year: int, last_year: int) -> None:
    """Download and store every year in [first_year, last_year], one request = one year = one partition.

    Each year file is overwritten as a whole (idempotent). The last year ends at the last available day.
    """
    src = cfg["sources"][NAME]
    raw_root = cfg["storage"]["raw_root"]
    first_day = date.fromisoformat(src["start_date"])
    last_day = last_available_day(cfg)
    years = range(max(first_year, first_day.year), min(last_year, last_day.year) + 1)
    print(f"{NAME}: backfill {years.start}..{years.stop - 1} ({len(years)} years)", flush=True)

    started = time.monotonic()
    total_cost = 0.0
    with make_client(cfg["providers"][src["provider"]]) as client:
        for i, year in enumerate(years, start=1):
            start = max(date(year, 1, 1), first_day)
            end = min(date(year, 12, 31), last_day)
            resp = fetch(client, cfg, start, end)
            df = to_frame(resp.json(), cfg)
            write_partition(df, raw_root, NAME, year)

            cost = float(resp.headers.get("X-RateLimit-Cost", 1))
            total_cost += cost
            elapsed = time.monotonic() - started
            print(
                f"{NAME}: {i}/{len(years)} year={year} rows={df.height} cost={cost:.1f} "
                f"total_cost={total_cost:.0f} elapsed={elapsed:.0f}s",
                flush=True,
            )
            if i < len(years):
                time.sleep(cost * om.SECONDS_PER_CALL)


def refresh(cfg: dict[str, Any], today: date | None = None) -> list[Path]:
    """The daily run: download the last REFRESH_DAYS days and replace them in the year files.

    Window: REFRESH_DAYS full days that end on the last available day, as a half-open UTC range
    [first day 00:00, day after the last day 00:00). In early January it touches two year files.
    Inside the window the stored rows become exactly the source's answer (storage.replace_window).
    """
    src = cfg["sources"][NAME]
    last_day = last_available_day(cfg, today)
    first_day = last_day - timedelta(days=REFRESH_DAYS - 1)
    start = datetime.combine(first_day, dtime.min, tzinfo=UTC)
    end = datetime.combine(last_day + timedelta(days=1), dtime.min, tzinfo=UTC)

    with make_client(cfg["providers"][src["provider"]]) as client:
        resp = fetch(client, cfg, first_day, last_day)
    df = to_frame(resp.json(), cfg)
    paths = replace_window(df, cfg["storage"]["raw_root"], NAME, start, end)

    years = ", ".join(p.parent.name for p in paths)
    print(
        f"{NAME}: refresh {first_day}..{last_day} rows={df.height} last_hour={df['time'].max()!s} "
        f"cost={resp.headers.get('X-RateLimit-Cost')} files={years}",
        flush=True,
    )
    return paths


def run(cfg: dict[str, Any]) -> list[Path]:
    """The scheduled run (schedule = daily): the 30-day refresh. Every source module has run(cfg) for the runner."""
    return refresh(cfg)
