"""Open-Meteo Seasonal SEAS5: ECMWF's monthly anomalies of temperature and precipitation for the next 6 months.

Settings: config.toml [sources.open_meteo_seasonal_seas5] and its provider, [providers.open_meteo].
Storage: one file with only the newest forecast, source=open_meteo_seasonal_seas5/data.parquet; one row per month.
SEAS5 is updated on the 5th of each month, so the source runs monthly (on the 6th). Units: K and mm (anomalies against
ECMWF's own climate, not against the 1991-2020 normal of this project). One request costs 1 call (2026-12-04).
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
NAME = "open_meteo_seasonal_seas5"


def schema(variables: list[str]) -> dict[str, pl.DataType]:
    """time = the first day of the month; one column per variable; the lineage columns."""
    return {"time": pl.Date(), **dict.fromkeys(variables, pl.Float64()), **om.LINEAGE_SCHEMA}


def fetch(client: httpx.Client, cfg: dict[str, Any]) -> httpx.Response:
    src = cfg["sources"][NAME]
    params = om.base_params(cfg) | {"monthly": ",".join(src["monthly"]), "models": ",".join(src["models"])}
    return get(client, src["url"], params, max_retries=cfg["providers"][src["provider"]]["max_retries"])


def to_frame(payload: dict[str, Any], cfg: dict[str, Any], ingested_at: datetime | None = None) -> pl.DataFrame:
    """Turn the JSON payload into one row per month. A month where every variable is null is dropped."""
    src = cfg["sources"][NAME]
    variables, (model,) = src["monthly"], src["models"]
    monthly = payload["monthly"]
    om.check_utc(payload, NAME)
    if list(monthly) != ["time", *variables]:
        raise ValueError(f"{NAME}: the API returned columns {list(monthly)}, expected {['time', *variables]}")

    df = (
        pl.DataFrame(monthly)
        .select(pl.col("time").str.to_date("%Y-%m-%d"), *[pl.col(v).cast(pl.Float64()) for v in variables])
        .filter(~pl.all_horizontal(pl.col(variables).is_null()))
        .with_columns(**om.lineage(NAME, model, payload, ingested_at or datetime.now(UTC)))
    )
    if df.is_empty():
        raise ValueError(f"{NAME}: no data (every value is null)")
    if df.schema != pl.Schema(schema(variables)):
        raise ValueError(f"{NAME}: schema {df.schema} does not match the expected schema")
    return df


def run(cfg: dict[str, Any]) -> Path:
    """The monthly run: download the newest forecast and overwrite the whole file (idempotent)."""
    src = cfg["sources"][NAME]
    with make_client(cfg["providers"][src["provider"]]) as client:
        resp = fetch(client, cfg)
    df = to_frame(resp.json(), cfg)
    path = write_partition(df, cfg["storage"]["raw_root"], NAME)
    print(
        f"{NAME}: months={df['time'].min()!s}..{df['time'].max()!s} rows={df.height} "
        f"cost={resp.headers.get('X-RateLimit-Cost')} file={path}",
        flush=True,
    )
    return path
