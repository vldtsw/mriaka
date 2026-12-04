"""What the Open-Meteo sources share: request params, column types, lineage columns, the UTC guard, rate limits.

Settings: config.toml [providers.open_meteo]. The source modules are sources/open_meteo_*.py.
"""

from __future__ import annotations

from typing import Any

import polars as pl

# Free API: 600 calls per minute. Pause after a request in proportion to what it cost,
# with a 20 % margin: cost x 60 s / 600 x 1.2 (decision 2026-12-04). One archive year costs ~29 calls -> ~3.5 s.
SECONDS_PER_CALL = 60 / 600 * 1.2

LINEAGE_SCHEMA = {
    "source": pl.String,
    "model": pl.String,
    "grid_latitude": pl.Float64,  # the API snaps Kyiv to a grid point, e.g. (50.5, 30.5)
    "grid_longitude": pl.Float64,
    "ingested_at": pl.Datetime("us", "UTC"),
}

# Codes and flags are integers; every measurement is a float, also when the JSON has an int (humidity 94).
INTEGER_COLUMNS = {"weather_code": pl.Int16, "is_day": pl.Int8}


def column_type(variable: str) -> pl.DataType:
    return INTEGER_COLUMNS.get(variable, pl.Float64)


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
        "grid_latitude": pl.lit(payload["latitude"], pl.Float64),
        "grid_longitude": pl.lit(payload["longitude"], pl.Float64),
        "ingested_at": pl.lit(ingested_at, pl.Datetime("us", "UTC")),
    }
