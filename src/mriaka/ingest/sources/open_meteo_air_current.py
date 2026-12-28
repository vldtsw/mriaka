"""Open-Meteo Air Quality (CAMS Europe), current=: the air in Kyiv now, one hourly value. The "Now" page.

Settings: config.toml [sources.open_meteo_air_current] and its provider, [providers.open_meteo].
Storage: one file with one row, source=open_meteo_air_current/data.parquet, overwritten every hour.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mriaka.ingest import open_meteo as om

NAME = "open_meteo_air_current"


def run(cfg: dict[str, Any]) -> Path:
    """Every hour: download the current values and overwrite the one-row file."""
    model = cfg["sources"][NAME]["model"]
    return om.run_current(cfg, NAME, model, {"domains": model})
