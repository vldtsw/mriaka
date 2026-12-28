"""Every enabled source in config.toml has a module that keeps the contract of mriaka.ingest.sources."""

from __future__ import annotations

import re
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


def test_the_docs_give_the_real_number_of_sources():
    # GitHub shows these files as they are, so the number is typed in; How it works counts it from the config.
    for file in ("README.md", "docs/architecture.md", "dbt/models/overview.md"):
        numbers = re.findall(r"\b(\d+) (?:free |open )?sources\b", (ROOT / file).read_text(encoding="utf-8"))
        assert numbers, f"{file}: the number of sources is not found"
        assert set(numbers) == {str(len(ENABLED))}, f"{file} says {numbers} sources, config.toml has {len(ENABLED)}"
