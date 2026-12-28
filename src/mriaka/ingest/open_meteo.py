"""What the Open-Meteo sources share: request params, column types, lineage columns, the UTC guard, rate limits,
and the three kinds of source: current (one row), hourly archive (one file per year), daily ensemble.

Settings: config.toml [providers.open_meteo]. The source modules are sources/open_meteo_*.py.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from datetime import time as dtime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest.http import get, make_client
from mriaka.ingest.storage import replace_window, write_partition

# Free API: 600 calls per minute. Pause after a request in proportion to what it cost,
# with a 20 % margin: cost x 60 s / 600 x 1.2 (decision 2026-12-04). One archive year costs ~29 calls -> ~3.5 s.
SECONDS_PER_CALL = 60 / 600 * 1.2

# The daily refresh of an archive downloads the last REFRESH_DAYS again, to pick up late data and corrections
# (ERA5T -> ERA5). How late the corrections come is not checked yet.
REFRESH_DAYS = 30

LINEAGE_SCHEMA = {
    "source": pl.String(),
    "model": pl.String(),
    "grid_latitude": pl.Float64(),  # the API snaps Kyiv to a grid point, e.g. (50.5, 30.5)
    "grid_longitude": pl.Float64(),
    "ingested_at": pl.Datetime("us", "UTC"),
}

# Codes and flags are integers; every measurement is a float, also when the JSON has an int (humidity 94).
INTEGER_COLUMNS = {"weather_code": pl.Int16(), "is_day": pl.Int8()}


def column_type(variable: str) -> pl.DataType:
    return INTEGER_COLUMNS.get(variable, pl.Float64())


def schema(variables: list[str]) -> dict[str, pl.DataType]:
    """The explicit output schema: time, one column per variable, then the lineage columns."""
    return {"time": pl.Datetime("us", "UTC"), **{v: column_type(v) for v in variables}, **LINEAGE_SCHEMA}


def base_params(cfg: dict[str, Any]) -> dict[str, Any]:
    """Params of every Open-Meteo request: the city and the time zone."""
    return {
        "latitude": cfg["location"]["latitude"],
        "longitude": cfg["location"]["longitude"],
        # Always UTC. Raw data is stored in UTC; dbt converts to the Kyiv day later. A local time zone here
        # is wrong anyway: Open-Meteo uses one fixed offset for the whole answer (GMT+2 even in summer).
        "timezone": "GMT",
    }


def check_utc(payload: dict[str, Any], name: str) -> None:
    """The times in the payload have no zone ("2024-01-01T00:00"); only utc_offset_seconds says they are UTC."""
    if payload.get("utc_offset_seconds") != 0:
        raise ValueError(f"{name}: times are not UTC (utc_offset_seconds={payload.get('utc_offset_seconds')})")


def lineage(name: str, model: str | pl.Expr, payload: dict[str, Any], ingested_at: Any) -> dict[str, pl.Expr]:
    """The lineage columns, for DataFrame.with_columns(**lineage(...))."""
    return {
        "source": pl.lit(name),
        "model": model if isinstance(model, pl.Expr) else pl.lit(model),
        "grid_latitude": pl.lit(payload["latitude"], pl.Float64()),
        "grid_longitude": pl.lit(payload["longitude"], pl.Float64()),
        "ingested_at": pl.lit(ingested_at, pl.Datetime("us", "UTC")),
    }


# --- Current values (current=): one row, overwritten on every run ---------------------------------------------------


def current_schema(variables: list[str]) -> dict[str, pl.DataType]:
    """time (start of the step, UTC), its length, one column per variable, the lineage columns."""
    base = schema(variables)
    return {"time": base.pop("time"), "interval_s": pl.Int32(), **base}


def current_frame(
    name: str, model: str, payload: dict[str, Any], variables: list[str], ingested_at: datetime
) -> pl.DataFrame:
    """The current block of an answer -> a one-row DataFrame with the explicit schema.

    Data quality: a payload where every variable is null fails, so the old file (and the "Now" page) stays.
    """
    current = payload["current"]
    check_utc(payload, name)
    if list(current) != ["time", "interval", *variables]:
        raise ValueError(f"{name}: the API returned keys {list(current)}, expected {['time', 'interval', *variables]}")
    if all(current[v] is None for v in variables):
        raise ValueError(f"{name}: no data at {current['time']} (every value is null)")

    df = pl.DataFrame({k: [v] for k, v in current.items()}).select(
        pl.col("time").str.to_datetime("%Y-%m-%dT%H:%M", time_zone="UTC"),
        pl.col("interval").cast(pl.Int32()).alias("interval_s"),
        *[pl.col(v).cast(column_type(v)) for v in variables],
        **lineage(name, model, payload, ingested_at),
    )
    if df.schema != pl.Schema(current_schema(variables)):
        raise ValueError(f"{name}: schema {df.schema} does not match the expected schema")
    return df


def run_current(cfg: dict[str, Any], name: str, model: str, params: dict[str, Any] | None = None) -> Path:
    """Download the current values and overwrite the one-row file (idempotent). `params`: the source's own ones."""
    src = cfg["sources"][name]
    provider = cfg["providers"][src["provider"]]
    query = base_params(cfg) | {"current": ",".join(src["current"])} | (params or {})
    with make_client(provider) as client:
        resp = get(client, src["url"], query, max_retries=provider["max_retries"])
    df = current_frame(name, model, resp.json(), src["current"], datetime.now(UTC))
    path = write_partition(df, cfg["storage"]["raw_root"], name)
    row = df.row(0, named=True)
    first = src["current"][0]
    print(
        f"{name}: time={row['time']} {first}={row[first]} cost={resp.headers.get('X-RateLimit-Cost')} file={path}",
        flush=True,
    )
    return path


# --- Hourly archives (ERA5, CAMS): one file per year -----------------------------------------------------------------
# `params` = the source's own request params, the ones that name its model (models=era5, domains=cams_europe).


def fetch_hourly(
    client: httpx.Client, cfg: dict[str, Any], name: str, params: dict[str, Any], start: date, end: date
) -> httpx.Response:
    """Download hourly data for [start, end] (both inclusive) and return the response.

    The caller reads the JSON with response.json() and the cost with the X-RateLimit-Cost header.
    """
    src = cfg["sources"][name]
    query = base_params(cfg) | {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "hourly": ",".join(src["hourly"]),
        **params,
    }
    return get(client, src["url"], query, max_retries=cfg["providers"][src["provider"]]["max_retries"])


def hourly_frame(
    name: str, model: str, payload: dict[str, Any], variables: list[str], ingested_at: datetime
) -> pl.DataFrame:
    """The hourly block of an answer -> a DataFrame with the explicit schema; one row per hour.

    Data quality: an hour where every variable is null is not data (era5_land before 1950 returns
    HTTP 200 with only nulls). Such rows are dropped, and a payload with no data at all fails.
    """
    hourly = payload["hourly"]
    check_utc(payload, name)
    if list(hourly) != ["time", *variables]:
        raise ValueError(f"{name}: the API returned columns {list(hourly)}, expected {['time', *variables]}")

    types = schema(variables)
    df = (
        pl.DataFrame(hourly)
        .select(
            pl.col("time").str.to_datetime("%Y-%m-%dT%H:%M", time_zone="UTC"),
            *[pl.col(v).cast(types[v]) for v in variables],
        )
        .filter(~pl.all_horizontal(pl.col(variables).is_null()))
        .with_columns(**lineage(name, model, payload, ingested_at))
    )
    if df.is_empty():
        raise ValueError(f"{name}: no data in {hourly['time'][:1]}..{hourly['time'][-1:]} (every value is null)")
    if df.schema != pl.Schema(types):
        raise ValueError(f"{name}: schema {df.schema} does not match the expected schema")
    return df


def last_available_day(cfg: dict[str, Any], name: str, today: date | None = None) -> date:
    """The archive is lag_days behind: the last full day it has."""
    return (today or datetime.now(UTC).date()) - timedelta(days=cfg["sources"][name]["lag_days"])


def archive_years(cfg: dict[str, Any], name: str, today: date | None = None) -> range:
    """Every year the archive has, from start_date to the last available day."""
    first = date.fromisoformat(cfg["sources"][name]["start_date"])
    return range(first.year, last_available_day(cfg, name, today).year + 1)


def backfill_hourly(
    cfg: dict[str, Any], name: str, params: dict[str, Any], years: Iterable[int], today: date | None = None
) -> None:
    """Download and store these years (the ones the archive has), one request = one year = one partition.

    Each year file is overwritten as a whole (idempotent). The last year ends at the last available day.
    """
    src = cfg["sources"][name]
    first_day = date.fromisoformat(src["start_date"])
    last_day = last_available_day(cfg, name, today)
    available = archive_years(cfg, name, today)
    todo = [y for y in years if y in available]
    if not todo:
        print(f"{name}: backfill: no year to download, the archive has {first_day}..{last_day}", flush=True)
        return
    print(f"{name}: backfill {todo[0]}..{todo[-1]} ({len(todo)} years)", flush=True)

    started = time.monotonic()
    total_cost = 0.0
    with make_client(cfg["providers"][src["provider"]]) as client:
        for i, year in enumerate(todo, start=1):
            start = max(date(year, 1, 1), first_day)
            end = min(date(year, 12, 31), last_day)
            resp = fetch_hourly(client, cfg, name, params, start, end)
            df = hourly_frame(name, src["model"], resp.json(), src["hourly"], datetime.now(UTC))
            write_partition(df, cfg["storage"]["raw_root"], name, year)

            cost = float(resp.headers.get("X-RateLimit-Cost", 1))
            total_cost += cost
            elapsed = time.monotonic() - started
            print(
                f"{name}: {i}/{len(todo)} year={year} rows={df.height} cost={cost:.1f} "
                f"total_cost={total_cost:.0f} elapsed={elapsed:.0f}s",
                flush=True,
            )
            if i < len(todo):
                time.sleep(cost * SECONDS_PER_CALL)


def refresh_hourly(cfg: dict[str, Any], name: str, params: dict[str, Any], today: date | None = None) -> list[Path]:
    """The daily run: download the last REFRESH_DAYS days and replace them in the year files.

    Window: REFRESH_DAYS full days that end on the last available day, as a half-open UTC range
    [first day 00:00, day after the last day 00:00). In early January it touches two year files.
    Inside the window the stored rows become exactly the source's answer (storage.replace_window).
    """
    src = cfg["sources"][name]
    last_day = last_available_day(cfg, name, today)
    first_day = last_day - timedelta(days=REFRESH_DAYS - 1)
    start = datetime.combine(first_day, dtime.min, tzinfo=UTC)
    end = datetime.combine(last_day + timedelta(days=1), dtime.min, tzinfo=UTC)

    with make_client(cfg["providers"][src["provider"]]) as client:
        resp = fetch_hourly(client, cfg, name, params, first_day, last_day)
    df = hourly_frame(name, src["model"], resp.json(), src["hourly"], datetime.now(UTC))
    paths = replace_window(df, cfg["storage"]["raw_root"], name, start, end)

    years = ", ".join(p.parent.name for p in paths)
    print(
        f"{name}: refresh {first_day}..{last_day} rows={df.height} last_hour={df['time'].max()!s} "
        f"cost={resp.headers.get('X-RateLimit-Cost')} files={years}",
        flush=True,
    )
    return paths


# --- Ensembles (Ensemble API: GEFS, GEM; Seasonal API: EC46) --------------------------------------------------------
# The answer has one column per member: <variable>_<model> is the control run and <variable>_memberNN_<model> are
# the perturbed members (GEFS 30, GEM 20, EC46 50; checked 2026-12-04). With one model there is no _<model> suffix.
# Only the mean, min and max over all members are stored, not every member (decision 2026-12-04): the "Months" page
# shows a mean and a range. Daily values are UTC days (timezone=GMT): a Kyiv day would need hourly members; a 2-3 hour
# shift is acceptable for a 45-day outlook (decision 2026-12-04).

MEMBER_STATS_SCHEMA = {
    "time": pl.Date(),
    "model": pl.String(),
    "variable": pl.String(),
    "mean": pl.Float64(),
    "min": pl.Float64(),
    "max": pl.Float64(),
    "members": pl.Int16(),  # members with a value on that day (control run included)
    **{k: v for k, v in LINEAGE_SCHEMA.items() if k != "model"},
}


def member_columns(columns: list[str], variable: str, model: str, models: list[str]) -> list[str]:
    """The control and member columns of one variable of one model, in the order of the answer."""
    suffix = "" if len(models) == 1 else re.escape(f"_{model}")
    pattern = re.compile(rf"{re.escape(variable)}(_member\d+)?{suffix}")
    return [c for c in columns if pattern.fullmatch(c)]


def member_stats(
    name: str, payload: dict[str, Any], variables: list[str], models: list[str], ingested_at: datetime
) -> pl.DataFrame:
    """The daily block of an ensemble answer -> one row per (day, model, variable): mean, min, max over the members.

    Data quality: every column of the answer must belong to a requested (variable, model); a day where every member
    is null is dropped (each model stops at its own horizon: GEFS ~34 days, GEM 36). A model with no data at all is
    a warning and the others are kept; an answer where every model is empty fails.
    """
    check_utc(payload, name)
    daily = payload["daily"]
    columns = [c for c in daily if c != "time"]
    # Cast every value column: a column with only nulls (a model past its horizon) would get the type Null.
    wide = pl.DataFrame(daily).with_columns(pl.col("time").str.to_date("%Y-%m-%d"), pl.col(columns).cast(pl.Float64()))

    frames, used = [], set()
    for model in models:
        for variable in variables:
            cols = member_columns(columns, variable, model, models)
            if not cols:
                raise ValueError(f"{name}: no columns for {variable} of {model}")
            used.update(cols)
            frames.append(
                wide.select(
                    "time",
                    model=pl.lit(model),
                    variable=pl.lit(variable),
                    mean=pl.mean_horizontal(cols),  # the horizontal functions skip nulls
                    min=pl.min_horizontal(cols),
                    max=pl.max_horizontal(cols),
                    members=pl.sum_horizontal(pl.col(cols).is_not_null()).cast(pl.Int16()),
                )
            )
    unexpected = set(columns) - used
    if unexpected:
        raise ValueError(f"{name}: unexpected columns {sorted(unexpected)[:5]} ({len(unexpected)})")

    df = (
        pl.concat(frames, how="vertical")
        .filter(pl.col("members") > 0)
        .with_columns(**{k: v for k, v in lineage(name, "", payload, ingested_at).items() if k != "model"})
        .sort("model", "variable", "time")
    )
    for model in models:
        if df.filter(pl.col("model") == model).is_empty():
            print(f"{name}: WARNING model {model} returned no data", flush=True)
    if df.is_empty():
        raise ValueError(f"{name}: no data from any model (every value is null)")
    if df.schema != pl.Schema(MEMBER_STATS_SCHEMA):
        raise ValueError(f"{name}: schema {df.schema} does not match the expected schema")
    return df


def fetch_daily_members(client: httpx.Client, cfg: dict[str, Any], name: str) -> httpx.Response:
    """Download the daily values of every member of the source's models (Ensemble or Seasonal API)."""
    src = cfg["sources"][name]
    params = base_params(cfg) | {
        "daily": ",".join(src["daily"]),
        "models": ",".join(src["models"]),
        "forecast_days": src["forecast_days"],
    }
    return get(client, src["url"], params, max_retries=cfg["providers"][src["provider"]]["max_retries"])


def run_daily_members(cfg: dict[str, Any], name: str, ingested_at: datetime | None = None) -> Path:
    """The daily run of an ensemble source: download, keep mean / min / max, overwrite the one file (idempotent)."""
    src = cfg["sources"][name]
    with make_client(cfg["providers"][src["provider"]]) as client:
        resp = fetch_daily_members(client, cfg, name)
    df = member_stats(name, resp.json(), src["daily"], src["models"], ingested_at or datetime.now(UTC))
    path = write_partition(df, cfg["storage"]["raw_root"], name)

    print(f"{name}: rows={df.height} cost={resp.headers.get('X-RateLimit-Cost')} file={path}", flush=True)
    per_model = df.group_by("model", maintain_order=True).agg(
        days=pl.col("time").n_unique(), last_day=pl.col("time").max(), members=pl.col("members").max()
    )
    for row in per_model.iter_rows(named=True):
        print(
            f"{name}:   {row['model']:<20} days={row['days']} last_day={row['last_day']} members={row['members']}",
            flush=True,
        )
    return path
