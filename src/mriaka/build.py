"""Build the static site from the JSON files that export.py wrote.

    uv run python -m mriaka.build

Reads site/data/daily.json; writes site/index.html. No data logic here: the page shows what the JSON says.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from mriaka.config import load_config
from mriaka.ingest.storage import atomic_write

TEMPLATES = Path(__file__).parent / "templates"


def environment() -> Environment:
    # StrictUndefined: a missing JSON field fails the build instead of printing an empty cell.
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=select_autoescape(["html", "j2"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["day_label"] = day_label
    env.filters["local_time"] = local_time
    env.filters["signed"] = signed
    env.filters["since"] = since
    return env


def day_label(iso_date: str, today: str) -> str:
    """'Today', 'Tomorrow', then 'Mon 7 Dec'."""
    day, first = date.fromisoformat(iso_date), date.fromisoformat(today)
    offset = (day - first).days
    if offset == 0:
        return "Today"
    if offset == 1:
        return "Tomorrow"
    return f"{day:%a} {day.day} {day:%b}"


def local_time(iso_utc: str, timezone: str) -> str:
    """'2026-12-04T09:17:03Z' -> '11:17' (Kyiv)."""
    return datetime.fromisoformat(iso_utc).astimezone(ZoneInfo(timezone)).strftime("%H:%M")


def since(iso_utc: str, timezone: str, today: str) -> str:
    """The Kyiv time of a past moment: '11:17' today, '3 Dec 11:17' on an earlier day."""
    moment = datetime.fromisoformat(iso_utc).astimezone(ZoneInfo(timezone))
    if moment.date() == date.fromisoformat(today):
        return f"{moment:%H:%M}"
    return f"{moment.day} {moment:%b %H:%M}"


def signed(value: float) -> str:
    """Temperatures with a real minus sign, and no '-0'."""
    text = f"{value:.0f}"
    return "0" if text == "-0" else text.replace("-", "−")


def render(daily: dict[str, Any]) -> str:
    return environment().get_template("index.html.j2").render(daily=daily)


def build_site(cfg: dict[str, Any]) -> Path:
    site = Path(cfg["storage"]["site_root"])
    daily = json.loads((site / "data" / "daily.json").read_text(encoding="utf-8"))
    html = render(daily)
    return atomic_write(site / "index.html", lambda tmp: tmp.write_text(html, encoding="utf-8"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mriaka.build", description=__doc__.split("\n")[0])
    parser.parse_args(argv)
    print(f"wrote {build_site(load_config())}")


if __name__ == "__main__":
    main()
