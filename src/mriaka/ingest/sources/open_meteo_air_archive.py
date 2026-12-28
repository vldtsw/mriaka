"""Open-Meteo Air Quality (CAMS Europe): hourly pollutants and pollen for Kyiv, 2013..yesterday.

Settings: config.toml [sources.open_meteo_air_archive] and its provider, [providers.open_meteo].
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from mriaka.ingest import open_meteo as om
from mriaka.ingest.storage import partition_path

NAME = "open_meteo_air_archive"


def params(cfg: dict[str, Any]) -> dict[str, Any]:
    return {"domains": cfg["sources"][NAME]["model"]}


def backfill(cfg: dict[str, Any], first_year: int, last_year: int) -> None:
    """Download and store every year in [first_year, last_year], one request = one year = one partition."""
    om.backfill_hourly(cfg, NAME, params(cfg), range(first_year, last_year + 1))


def run(cfg: dict[str, Any], today: date | None = None) -> list[Path]:
    """The scheduled run (daily): first the years that have no file yet, then the 30-day refresh.

    So the first run on `main` downloads the whole history by itself, and a run that broke half way is finished by the
    next one: no local backfill that has to be pushed to the `data` branch between two runs.
    """
    raw_root = cfg["storage"]["raw_root"]
    missing = [y for y in om.archive_years(cfg, NAME, today) if not partition_path(raw_root, NAME, y).exists()]
    if missing:
        om.backfill_hourly(cfg, NAME, params(cfg), missing, today)
    return om.refresh_hourly(cfg, NAME, params(cfg), today)
