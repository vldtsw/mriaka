"""Build the static site from the JSON files that export.py wrote.

    uv run python -m mriaka.build        (then scripts/tailwind.sh builds site/static/app.css)

Reads site/data/*.json (daily, now, ...) and the chart options site/data/charts/*.json; writes one HTML file per page
into site/ (each chart's option goes into its page), the service worker site/sw.js, and copies
src/mriaka/static/ (fonts, scripts, icons, the web app manifest) to site/static/. No data logic here: the pages show what the JSON says.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from mriaka.config import attributed_providers, load_config
from mriaka.export_common import whole_degrees
from mriaka.ingest.storage import atomic_write
from mriaka.weather_codes import icon_name, weather

PACKAGE = Path(__file__).parent
TEMPLATES = PACKAGE / "templates"
STATIC = PACKAGE / "static"
STYLES = PACKAGE / "styles"


@dataclass(frozen=True)
class Page:
    file: str  # the output file in site/, e.g. "7-days.html"
    template: str
    tab: str | None  # the bottom-menu tab it belongs to (aria-current); None = not in the menu


# The bottom menu, in order: (tab, label, icon, file). Working names.
TABS = [
    ("now", "Now", "now", "index.html"),
    ("7-days", "7 days", "days", "7-days.html"),
    ("months", "Months", "months", "months.html"),
    ("history", "History", "history", "history.html"),
]

PAGES = [
    Page("index.html", "index.html.j2", "now"),
    Page("7-days.html", "7-days.html.j2", "7-days"),
    Page("months.html", "months.html.j2", "months"),
    Page("history.html", "history.html.j2", "history"),
    Page("sources.html", "sources.html.j2", None),
    Page("how-it-works.html", "how-it-works.html.j2", None),
]

# When the pipeline starts: the cron "17,37,57 * * * *" of the Cloudflare Worker (trigger/worker.js), that is the
# first run at minute RUN_MINUTE_UTC of every hour and then one every RUN_EVERY_MINUTES (60 must be a multiple of it).
# The service worker uses it to know until when a saved page is still the newest one.
RUN_MINUTE_UTC = 17
RUN_EVERY_MINUTES = 20

# How often each source is downloaded, as the How it works page says it (config.toml: schedule).
SCHEDULE_TEXT = {
    "every_run": f"every {RUN_EVERY_MINUTES} minutes",
    "hourly": "every hour",
    "daily": "every day",
    "monthly": "every month",
}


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
    env.filters["hour"] = hour
    env.filters["duration"] = duration
    env.filters["compass"] = compass
    env.filters["pressure_trend"] = pressure_trend
    env.filters["precipitation_text"] = precipitation_text
    env.filters["wet_hour_text"] = wet_hour_text
    env.filters["weather_label"] = lambda code: weather(code).label
    env.filters["weather_icon"] = icon_name
    env.globals["sun_state"] = sun_state
    # `tojson` writes a chart option into its page (the `chart` macro): compact, and "−" as one character, not \u2212.
    env.policies["json.dumps_kwargs"] = {"sort_keys": False, "separators": (",", ":"), "ensure_ascii": False}
    return env


def day_label(iso_date: str, today: str, short: bool = False) -> str:
    """'Today', 'Tomorrow', then 'Mon 7 Dec'. Short (a row of the 7 days page): 'Today', then 'Sat 5'."""
    day, first = date.fromisoformat(iso_date), date.fromisoformat(today)
    offset = (day - first).days
    if offset == 0:
        return "Today"
    if short:
        return f"{day:%a} {day.day}"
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
    return whole_degrees(value)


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


def hour(iso_utc: str, timezone: str) -> str:
    """'2026-12-04T14:00:00Z' -> '16' (the Kyiv hour)."""
    return datetime.fromisoformat(iso_utc).astimezone(ZoneInfo(timezone)).strftime("%H")


def duration(minutes: int) -> str:
    """495 -> '8 h 15 min'; 45 -> '45 min'."""
    h, m = divmod(int(minutes), 60)
    return f"{h} h {m} min" if h else f"{m} min"


COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def compass(degrees: float) -> str:
    """Where the wind comes FROM, as one of 8 points: 319° -> 'NW'."""
    return COMPASS[round(degrees / 45) % 8]


# The pressure tendency over 3 hours. Our rule: a change below 1 hPa is "steady" (not checked against a standard).
PRESSURE_STEADY_HPA = 1.0


def pressure_trend(change_3h_hpa: float | None) -> str:
    if change_3h_hpa is None or abs(change_3h_hpa) < PRESSURE_STEADY_HPA:
        return "steady"
    return "rising" if change_3h_hpa > 0 else "falling"


def precipitation_text(code: int | None, mm: float | None) -> str:
    """'snow about 3 mm', 'rain about 0.4 mm' or 'dry' (the Tomorrow card)."""
    if not mm:
        return "dry"
    kind = weather(code).kind or "rain or snow"
    return f"{kind} about {mm:.0f} mm" if mm >= 1 else f"{kind} about {mm:.1f} mm"


def wet_hour_text(next_wet_hour: dict[str, Any] | None, timezone: str) -> str:
    """'snow from 18:00', 'snow now', 'light snow on and off' or 'dry for the rest of today' (the line under the
    temperature). Not "until midnight": a page built just after midnight would mean the next one, 24 hours away."""
    if next_wet_hour is None:
        return "dry for the rest of today"
    kind = weather(next_wet_hour["weather_code"]).kind or "rain or snow"
    if next_wet_hour.get("on_and_off"):
        return f"light {kind} on and off"
    if next_wet_hour["now"]:
        return f"{kind} now"
    return f"{kind} from {local_time(next_wet_hour['time'], timezone)}"


# The small sun arc on the Now page (templates/index.html.j2): an ellipse from (6, 36) over the top to (90, 36).
ARC_CENTRE, ARC_RX, ARC_RY = (48.0, 36.0), 42.0, 32.0


def sun_state(sun: dict[str, Any], at_iso: str) -> dict[str, Any]:
    """Where the sun is at a moment: the share of the daylight that has passed (None at night), the point of the
    dot on the arc, and the text "Sunset in 1 h 35 min" / "Sunrise in 9 h 20 min".
    The page shows it for the build time; static/now.js computes it again when the page is opened."""
    at = datetime.fromisoformat(at_iso)
    sunrise, sunset = datetime.fromisoformat(sun["sunrise"]), datetime.fromisoformat(sun["sunset"])
    if at < sunrise:
        fraction, text = None, f"Sunrise in {duration((sunrise - at).total_seconds() // 60)}"
    elif at < sunset:
        fraction = (at - sunrise) / (sunset - sunrise)
        text = f"Sunset in {duration((sunset - at).total_seconds() // 60)}"
    else:
        next_sunrise = datetime.fromisoformat(sun["next_sunrise"])
        fraction, text = None, f"Sunrise in {duration((next_sunrise - at).total_seconds() // 60)}"
    x = y = None
    if fraction is not None:
        angle = math.pi * fraction
        x = round(ARC_CENTRE[0] - ARC_RX * math.cos(angle), 1)
        y = round(ARC_CENTRE[1] - ARC_RY * math.sin(angle), 1)
    return {"fraction": fraction, "x": x, "y": y, "text": text}


def site_context(cfg: dict[str, Any]) -> dict[str, Any]:
    """What every page shares: the city, the menu, the credits for every provider whose data is shown, and the
    enabled sources (the How it works page)."""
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
        "sources": [
            {"title": src["title"], "schedule": SCHEDULE_TEXT[src["schedule"]]}
            for src in cfg["sources"].values()
            if src.get("enabled", True)
        ],
    }


def render(page: Page, site: dict[str, Any], data: dict[str, Any]) -> str:
    """`data` = the JSON files of site/data by name: data["daily"], data["now"], and data["charts"][<chart name>]."""
    template = environment().get_template(page.template)
    return template.render(site=site, page=page.tab, **data)


def copy_static(site_root: Path) -> None:
    """Fonts and scripts, as they are. site/static/app.css is written by scripts/tailwind.sh, not copied."""
    shutil.copytree(STATIC, site_root / "static", dirs_exist_ok=True)


# The service worker (templates/sw.js.j2 -> site/sw.js). It sits at the site root, because a service worker controls
# only its own folder and the folders under it.
SERVICE_WORKER = "sw.js"
# What every page needs, cached when the service worker is installed (with every page): the whole site then opens
# offline after one visit. Not ECharts (about 200 KB gzip): sw.js caches it the first time a chart is drawn.
PRECACHE_STATIC = [
    "static/app.css",
    "static/fonts/space-grotesk-latin.woff2",
    "static/charts.js",
    "static/now.js",
    "static/pwa.js",
    "static/manifest.webmanifest",
    "static/favicon-kyiv.svg",
    "static/icons/icon-kyiv.svg",
    "static/icons/icon-kyiv-192.png",
]


def code_version(roots: tuple[Path, ...] = (STATIC, TEMPLATES, STYLES, PACKAGE / "build.py")) -> str:
    """A short hash of the code that makes site/static/ (app.css comes from the templates and build.py too).

    It names the service worker cache. It changes only when this code changes, not on every build, so the
    phones of the readers download the static files again only when they really changed.
    """
    digest = hashlib.sha256()
    for root in roots:
        files = sorted(p for p in root.rglob("*") if p.is_file()) if root.is_dir() else [root]
        for path in files:
            digest.update(path.relative_to(root.parent).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def render_service_worker(version: str) -> str:
    # "./" too: the browser asks for the folder (…/mriaka/), not for index.html.
    pages = ["./", *(page.file for page in PAGES)]
    return (
        environment()
        .get_template(f"{SERVICE_WORKER}.j2")
        .render(
            cache_name=f"mriaka-{version}",
            precache=pages + PRECACHE_STATIC,
            run_minute=RUN_MINUTE_UTC,
            run_every_minutes=RUN_EVERY_MINUTES,
        )
    )


def read_data(site_root: Path) -> dict[str, Any]:
    """What the export wrote, for `render`: site/data/<name>.json as data[<name>], and every chart option
    site/data/charts/<name>.json as data["charts"][<name>]."""

    def read(folder: Path) -> dict[str, Any]:
        return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(folder.glob("*.json"))}

    return read(site_root / "data") | {"charts": read(site_root / "data" / "charts")}


def build_site(cfg: dict[str, Any]) -> list[Path]:
    site_root = Path(cfg["storage"]["site_root"])
    data = read_data(site_root)
    site = site_context(cfg)
    written = []
    for page in PAGES:
        html = render(page, site, data)
        written.append(atomic_write(site_root / page.file, lambda tmp, html=html: tmp.write_text(html, "utf-8")))
    worker = render_service_worker(code_version())
    written.append(atomic_write(site_root / SERVICE_WORKER, lambda tmp: tmp.write_text(worker, "utf-8")))
    copy_static(site_root)
    return written


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m mriaka.build", description=__doc__.split("\n")[0])
    parser.parse_args(argv)
    for path in build_site(load_config()):
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
