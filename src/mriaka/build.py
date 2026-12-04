"""Build the static site from the JSON files that export.py wrote.

    uv run python -m mriaka.build        (then scripts/tailwind.sh builds site/static/app.css)

Reads site/data/*.json; writes one HTML file per page into site/ and copies src/mriaka/static/ (fonts, scripts) to
site/static/. No data logic here: the pages show what the JSON says.
"""

from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from mriaka.config import attributed_providers, load_config
from mriaka.ingest.storage import atomic_write

PACKAGE = Path(__file__).parent
TEMPLATES = PACKAGE / "templates"
STATIC = PACKAGE / "static"


@dataclass(frozen=True)
class Page:
    file: str  # the output file in site/, e.g. "7-days.html"
    template: str
    tab: str | None  # the bottom-menu tab it belongs to (aria-current); None = not in the menu
    extra: dict[str, str] = field(default_factory=dict)  # page-specific text for a shared template


# The bottom menu, in order: (tab, label, icon, file). Working names (PLAN.md «Сторінки»).
TABS = [
    ("now", "Now", "now", "index.html"),
    ("7-days", "7 days", "days", "7-days.html"),
    ("months", "Months", "months", "months.html"),
    ("history", "History", "history", "history.html"),
]

PAGES = [
    Page("index.html", "index.html.j2", "now"),
    Page("7-days.html", "7-days.html.j2", "7-days"),
    Page(
        "months.html",
        "coming-soon.html.j2",
        "months",
        {"heading": "Months", "about": "The next 45 days and the next 6 months: ensembles and seasonal forecasts."},
    ),
    Page(
        "history.html",
        "coming-soon.html.j2",
        "history",
        {"heading": "History", "about": "This day in history since 1881, and how far each day is from the normal."},
    ),
    Page("sources.html", "sources.html.j2", None),
]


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
    env.filters["local_day"] = local_day
    env.filters["local_time"] = local_time
    env.filters["signed"] = signed
    env.filters["since"] = since
    env.filters["temperature_class"] = temperature_class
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


def local_day(iso_utc: str, timezone: str) -> str:
    """'2026-12-04T09:17:03Z' -> 'Fri 4 Dec' (the Kyiv date)."""
    moment = datetime.fromisoformat(iso_utc).astimezone(ZoneInfo(timezone))
    return f"{moment:%a} {moment.day} {moment:%b}"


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


FROST_BELOW_C = 0.0
HEAT_FROM_C = 25.0


def temperature_class(value: float) -> str:
    """The text colour of a temperature: frost blue, heat orange, the rest plain.

    The colour is never the only signal (the number is always there), so colour-blind readers lose nothing.
    Tailwind finds these class names in this file (styles/app.css: @source "../build.py").
    """
    if round(value) < FROST_BELOW_C:  # the shown (rounded) value decides, so "−0" never looks like frost
        return "text-cold"
    if value >= HEAT_FROM_C:
        return "text-warm"
    return "text-text"


def site_context(cfg: dict[str, Any]) -> dict[str, Any]:
    """What every page shares: the city, the menu and the credits for every provider whose data is shown."""
    providers = cfg["providers"]
    return {
        "location": cfg["location"]["name"],
        "tabs": [{"page": tab, "label": label, "icon": icon, "href": href} for tab, label, icon, href in TABS],
        "attribution": [
            {
                "name": providers[p]["name"],
                "short": providers[p].get("short", providers[p]["name"]),
                "home": providers[p]["home"],
                "licence": providers[p]["licence"],
                "licence_url": providers[p].get("licence_url", ""),
                "credit": providers[p]["credit"],
            }
            for p in attributed_providers(cfg)
        ],
    }


def render(page: Page, site: dict[str, Any], daily: dict[str, Any]) -> str:
    template = environment().get_template(page.template)
    return template.render(site=site, page=page.tab, daily=daily, **page.extra)


def copy_static(site_root: Path) -> None:
    """Fonts and scripts, as they are. site/static/app.css is written by scripts/tailwind.sh, not copied."""
    shutil.copytree(STATIC, site_root / "static", dirs_exist_ok=True)


def build_site(cfg: dict[str, Any]) -> list[Path]:
    site_root = Path(cfg["storage"]["site_root"])
    daily = json.loads((site_root / "data" / "daily.json").read_text(encoding="utf-8"))
    site = site_context(cfg)
    written = []
    for page in PAGES:
        html = render(page, site, daily)
        written.append(atomic_write(site_root / page.file, lambda tmp, html=html: tmp.write_text(html, "utf-8")))
    copy_static(site_root)
    return written


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mriaka.build", description=__doc__.split("\n")[0])
    parser.parse_args(argv)
    for path in build_site(load_config()):
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
