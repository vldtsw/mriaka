"""Open-Meteo Archive (ERA5): hourly reanalysis for Kyiv, 1940..today - lag_days.

Settings: config.toml [sources.open_meteo_archive] and its provider, [providers.open_meteo].
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl

from mriaka.ingest import open_meteo as om

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "open_meteo_archive"

schema = om.schema  # time, one column per hourly variable, lineage columns


def params(cfg: dict[str, Any]) -> dict[str, Any]:
    return {"models": cfg["sources"][NAME]["model"]}


def to_frame(payload: dict[str, Any], cfg: dict[str, Any], ingested_at: datetime | None = None) -> pl.DataFrame:
    """Turn the JSON payload into a DataFrame with the explicit schema; one row per hour."""
    src = cfg["sources"][NAME]
    return om.hourly_frame(NAME, src["model"], payload, src["hourly"], ingested_at or datetime.now(UTC))


def backfill(cfg: dict[str, Any], first_year: int, last_year: int) -> None:
    """Download and store every year in [first_year, last_year], one request = one year = one partition."""
    om.backfill_hourly(cfg, NAME, params(cfg), range(first_year, last_year + 1))


def refresh(cfg: dict[str, Any], today: date | None = None) -> list[Path]:
    """The daily run: download the last om.REFRESH_DAYS days and replace them in the year files."""
    return om.refresh_hourly(cfg, NAME, params(cfg), today)


def run(cfg: dict[str, Any]) -> list[Path]:
    """The scheduled run (schedule = daily): the 30-day refresh. Every source module has run(cfg) for the runner."""
    return refresh(cfg)
