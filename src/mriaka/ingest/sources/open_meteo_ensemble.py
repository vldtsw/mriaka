"""Open-Meteo Ensemble: GEFS 0.5° and GEM, daily, ~36 days; mean / min / max over the members.

Used only on the "Months" page, not in the 7-day mean (decision 2026-12-04: ECMWF Ensemble would be a second
ECMWF vote, so it is not requested). One request costs ~67 calls: Open-Meteo counts every member (2026-12-04).

Settings: config.toml [sources.open_meteo_ensemble] and its provider, [providers.open_meteo].
Storage: one file with only the newest forecast, source=open_meteo_ensemble/data.parquet; one row per (day, model, variable).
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
NAME = "open_meteo_ensemble"

SCHEMA = om.MEMBER_STATS_SCHEMA


def fetch(client: httpx.Client, cfg: dict[str, Any]) -> httpx.Response:
    return om.fetch_daily_members(client, cfg, NAME)


def to_frame(payload: dict[str, Any], cfg: dict[str, Any], ingested_at: datetime) -> pl.DataFrame:
    src = cfg["sources"][NAME]
    return om.member_stats(NAME, payload, src["daily"], src["models"], ingested_at)


def run(cfg: dict[str, Any]) -> Path:
    """The daily run: download the newest forecast and overwrite the whole file (idempotent)."""
    return om.run_daily_members(cfg, NAME)
