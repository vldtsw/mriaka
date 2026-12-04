"""Project settings from config.toml (city, storage paths, schedules, providers, sources)."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

CONFIG_PATH = Path("config.toml")

SCHEDULES = ("hourly", "daily", "monthly")


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    with path.open("rb") as f:
        cfg = tomllib.load(f)
    validate_config(cfg)
    return cfg


def validate_config(cfg: dict[str, Any]) -> None:
    """Fail at load time on a broken [sources.*] section, not in the middle of an hourly run.

    For every source in cfg["sources"], raise ValueError (with the source name in the message) if:
    - "provider" is missing, or is not a key of cfg["providers"];
    - "schedule" is missing, or is not one of SCHEDULES;
    - "url" is missing;
    - "title" (the name the site shows, e.g. in a warning) is missing or empty.
    "enabled" is optional (default True); if present, it must be a bool.
    Return None when everything is valid.
    """
    providers = cfg.get("providers", {})
    for name, src in cfg.get("sources", {}).items():
        provider = src.get("provider")
        if provider not in providers:
            raise ValueError(f"[sources.{name}]: provider {provider!r} is not one of {sorted(providers)}")
        schedule = src.get("schedule")
        if schedule not in SCHEDULES:
            raise ValueError(f"[sources.{name}]: schedule {schedule!r} is not one of {SCHEDULES}")
        if "url" not in src:
            raise ValueError(f"[sources.{name}]: url is missing")
        if not isinstance(src.get("title"), str) or not src["title"].strip():
            raise ValueError(f"[sources.{name}]: title is missing")
        if not isinstance(src.get("enabled", True), bool):
            # One exception type for every config problem, so callers catch one thing.
            raise ValueError(f"[sources.{name}]: enabled must be true or false, not {src['enabled']!r}")  # noqa: TRY004
