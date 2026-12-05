"""Open-Meteo Forecast: hourly forecasts of several independent models for Kyiv, past_days + forecast_days.

Settings: config.toml [sources.open_meteo_forecast] and its provider, [providers.open_meteo].
Storage: one file with only the newest forecast, source=open_meteo_forecast/data.parquet (no forecast history).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest import open_meteo as om
from mriaka.ingest.http import get, make_client
from mriaka.ingest.storage import write_partition

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "open_meteo_forecast"

schema = om.schema  # the same columns as open_meteo_archive, so staging can union both


def fetch(client: httpx.Client, cfg: dict[str, Any]) -> httpx.Response:
    """Download the hourly forecast of every model in one request and return the response."""
    src = cfg["sources"][NAME]
    params = om.base_params(cfg) | {
        "hourly": ",".join(src["hourly"]),
        "models": ",".join(src["models"]),
        "past_days": src["past_days"],
        "forecast_days": src["forecast_days"],
    }
    provider = cfg["providers"][src["provider"]]
    return get(client, src["url"], params, max_retries=provider["max_retries"])


def column_name(variable: str, model: str, models: list[str]) -> str:
    """The API's column for one variable of one model: temperature_2m_gfs_seamless.

    With only one model in the request the API leaves out the suffix: temperature_2m (checked by curl 2026-12-04).
    """
    return variable if len(models) == 1 else f"{variable}_{model}"


def to_frame(payload: dict[str, Any], cfg: dict[str, Any], ingested_at: datetime | None = None) -> pl.DataFrame:
    """Turn the wide JSON payload into a long DataFrame: one row per (model, time), one column per variable.

    Data quality: each model stops at its own horizon (UKMO ~7 days, GFS 16), and the API fills the hours after it
    with nulls. A (model, hour) where every variable is null is not data and is dropped; a row with some nulls is
    kept (ECMWF rain ends a few hours before its temperature). A model with no data at all gives a warning and the
    other models are kept (decision 2026-12-04); a payload where every model is empty fails.
    """
    src = cfg["sources"][NAME]
    variables, models = src["hourly"], src["models"]
    hourly = payload["hourly"]
    om.check_utc(payload, NAME)

    expected = {"time"} | {column_name(v, m, models) for m in models for v in variables}
    missing, unexpected = expected - set(hourly), set(hourly) - expected
    if missing or unexpected:
        raise ValueError(f"{NAME}: columns missing {sorted(missing)}, unexpected {sorted(unexpected)}")

    wide = pl.DataFrame(hourly).with_columns(pl.col("time").str.to_datetime("%Y-%m-%dT%H:%M", time_zone="UTC"))
    # Wide -> long: one select per model renames its columns to the plain variable names.
    per_model = [
        wide.select(
            "time",
            *[pl.col(column_name(v, m, models)).cast(om.column_type(v)).alias(v) for v in variables],
        )
        .filter(~pl.all_horizontal(pl.col(variables).is_null()))
        .with_columns(**om.lineage(NAME, m, payload, ingested_at or datetime.now(UTC)))
        for m in models
    ]
    for m, df in zip(models, per_model, strict=True):
        if df.is_empty():
            print(f"{NAME}: WARNING model {m} returned no data", flush=True)

    df = pl.concat(per_model, how="vertical").sort("model", "time")
    if df.is_empty():
        raise ValueError(f"{NAME}: no data from any model (every value is null)")
    if df.schema != pl.Schema(schema(variables)):
        raise ValueError(f"{NAME}: schema {df.schema} does not match the expected schema")
    return df


def run(cfg: dict[str, Any]) -> Path:
    """The hourly run: download the newest forecast and overwrite the whole file (idempotent)."""
    src = cfg["sources"][NAME]
    with make_client(cfg["providers"][src["provider"]]) as client:
        resp = fetch(client, cfg)
    df = to_frame(resp.json(), cfg)
    path = write_partition(df, cfg["storage"]["raw_root"], NAME)

    per_model = df.group_by("model", maintain_order=True).agg(rows=pl.len(), last_hour=pl.col("time").max())
    print(
        f"{NAME}: rows={df.height} hours={df['time'].min()!s}..{df['time'].max()!s} "
        f"cost={resp.headers.get('X-RateLimit-Cost')} file={path}",
        flush=True,
    )
    for row in per_model.iter_rows(named=True):
        print(f"{NAME}:   {row['model']:<22} rows={row['rows']:>4} last_hour={row['last_hour']}", flush=True)
    return path
