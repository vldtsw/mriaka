"""Open-Meteo Seasonal EC46: ECMWF's daily 45-day forecast, 51 members; mean / min / max over the members.

The main source of the "Months" page; updated daily ~20:30 UTC. The Seasonal API snaps Kyiv to another grid point
(50.445, 30.414) than the other Open-Meteo APIs (50.5, 30.5). One request costs 1 call (2026-12-04).

Settings: config.toml [sources.open_meteo_seasonal_ec46] and its provider, [providers.open_meteo].
Storage: one file with only the newest forecast, source=open_meteo_seasonal_ec46/data.parquet; one row per (day, model, variable).
The shape of the answer and the statistics are shared with the other ensemble source: open_meteo.member_stats.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest import open_meteo as om

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "open_meteo_seasonal_ec46"

SCHEMA = om.MEMBER_STATS_SCHEMA


def fetch(client: httpx.Client, cfg: dict[str, Any]) -> httpx.Response:
    return om.fetch_daily_members(client, cfg, NAME)


def to_frame(payload: dict[str, Any], cfg: dict[str, Any], ingested_at: datetime) -> pl.DataFrame:
    src = cfg["sources"][NAME]
    return om.member_stats(NAME, payload, src["daily"], src["models"], ingested_at)


def run(cfg: dict[str, Any]) -> Path:
    """The daily run: download the newest forecast and overwrite the whole file (idempotent)."""
    return om.run_daily_members(cfg, NAME)
