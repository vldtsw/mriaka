"""Every enabled source in config.toml has a module that keeps the contract of mriaka.ingest.sources."""

from __future__ import annotations

from pathlib import Path

from mriaka.config import load_config
from mriaka.ingest.runner import load_source
from mriaka.ingest.sources import ArchiveSource, Source

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config(ROOT / "config.toml")
ARCHIVES = {
    "open_meteo_archive",
    "open_meteo_air_archive",
    "nasa_power",
    "noaa_ghcnh",
}  # the sources with a full-history backfill


ENABLED = sorted(name for name, src in CFG["sources"].items() if src.get("enabled", True))


def test_every_module_keeps_the_contract():
    for name in ENABLED:
        module = load_source(name)
        assert isinstance(module, Source), f"sources/{name}.py is missing, or has no NAME or run()"
        assert module.NAME == name
        assert isinstance(module, ArchiveSource) == (name in ARCHIVES), name
