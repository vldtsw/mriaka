"""Open-Meteo current weather (current=): one value for Kyiv, updated every 15 minutes. The "Now" page.

Settings: config.toml [sources.open_meteo_current] and its provider, [providers.open_meteo].
Storage: one file with one row, source=open_meteo_current/data.parquet, overwritten on every run.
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
NAME = "open_meteo_current"

# Without models= the API picks the model itself. Never send models=: then current= is the first model's value.
MODEL = "best_match"


def schema(variables: list[str]) -> dict[str, pl.DataType]:
    """time (start of the 15-minute step, UTC), its length, one column per variable, the lineage columns."""
    base = om.schema(variables)
    return {"time": base.pop("time"), "interval_s": pl.Int32, **base}


def fetch(client: httpx.Client, cfg: dict[str, Any]) -> httpx.Response:
    """Download the current values and return the response."""
    src = cfg["sources"][NAME]
    params = om.base_params(cfg) | {"current": ",".join(src["current"])}
    provider = cfg["providers"][src["provider"]]
    return get(client, src["url"], params, max_retries=provider["max_retries"])


def to_frame(payload: dict[str, Any], cfg: dict[str, Any], ingested_at: datetime | None = None) -> pl.DataFrame:
    """Turn the JSON payload into a one-row DataFrame with the explicit schema.

    Data quality: a payload where every variable is null fails, so the old file (and the "Now" page) stays.
    """
    variables = cfg["sources"][NAME]["current"]
    current = payload["current"]
    om.check_utc(payload, NAME)
    if list(current) != ["time", "interval", *variables]:
        raise ValueError(f"{NAME}: the API returned keys {list(current)}, expected {['time', 'interval', *variables]}")
    if all(current[v] is None for v in variables):
        raise ValueError(f"{NAME}: no data at {current['time']} (every value is null)")

    df = pl.DataFrame({k: [v] for k, v in current.items()}).select(
        pl.col("time").str.to_datetime("%Y-%m-%dT%H:%M", time_zone="UTC"),
        pl.col("interval").cast(pl.Int32).alias("interval_s"),
        *[pl.col(v).cast(om.column_type(v)) for v in variables],
        **om.lineage(NAME, MODEL, payload, ingested_at or datetime.now(UTC)),
    )
    if df.schema != pl.Schema(schema(variables)):
        raise ValueError(f"{NAME}: schema {df.schema} does not match the expected schema")
    return df


def run(cfg: dict[str, Any]) -> Path:
    """The hourly run: download the current values and overwrite the one-row file (idempotent)."""
    src = cfg["sources"][NAME]
    with make_client(cfg["providers"][src["provider"]]) as client:
        resp = fetch(client, cfg)
    df = to_frame(resp.json(), cfg)
    path = write_partition(df, cfg["storage"]["raw_root"], NAME)
    row = df.row(0, named=True)
    print(
        f"{NAME}: time={row['time']} temperature_2m={row['temperature_2m']} "
        f"cost={resp.headers.get('X-RateLimit-Cost')} file={path}",
        flush=True,
    )
    return path
