"""What the Open-Meteo sources share: request params, column types, lineage columns, the UTC guard, rate limits.

Settings: config.toml [providers.open_meteo]. The source modules are sources/open_meteo_*.py.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest.http import get, make_client
from mriaka.ingest.storage import write_partition

# Free API: 600 calls per minute. Pause after a request in proportion to what it cost,
# with a 20 % margin: cost x 60 s / 600 x 1.2 (decision 2026-12-04). One archive year costs ~29 calls -> ~3.5 s.
SECONDS_PER_CALL = 60 / 600 * 1.2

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
