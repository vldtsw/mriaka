"""Open-Meteo current weather (current=): one value for Kyiv, updated every 15 minutes. The "Now" page.

Settings: config.toml [sources.open_meteo_current] and its provider, [providers.open_meteo].
Storage: one file with one row, source=open_meteo_current/data.parquet, overwritten on every run.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mriaka.ingest import open_meteo as om

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "open_meteo_current"

# Without models= the API picks the model itself. Never send models=: then current= is the first model's value.
MODEL = "best_match"


def run(cfg: dict[str, Any]) -> Path:
    """Every run: download the current values and overwrite the one-row file."""
    return om.run_current(cfg, NAME, MODEL)
