"""The PWA: the web app manifest, the icons, and the service worker that build.py writes (site/sw.js)."""

import json
import re
from pathlib import Path

from mriaka.build import (
    PAGES,
    PRECACHE_STATIC,
    RUN_EVERY_MINUTES,
    RUN_MINUTE_UTC,
    STATIC,
    render_service_worker,
)
from mriaka.charts import COLOURS

ROOT = Path(__file__).resolve().parents[1]


def test_every_precached_static_file_exists():
    # app.css is written by scripts/tailwind.sh after build.py, so it is not in src/mriaka/static/.
    for url in PRECACHE_STATIC:
        if url != "static/app.css":
            assert (STATIC / url.removeprefix("static/")).exists(), url


def test_service_worker_run_minutes_match_the_cloudflare_cron():
    # The worker shows a saved page at once until the next run; a wrong minute would show old pages without an error.
    cron = re.search(r'Cron Trigger: "([\d,]+) \* \* \* \*"', (ROOT / "trigger" / "worker.js").read_text()).group(1)
    assert 60 % RUN_EVERY_MINUTES == 0  # the same minutes in every hour
    assert [int(m) for m in cron.split(",")] == list(range(RUN_MINUTE_UTC % RUN_EVERY_MINUTES, 60, RUN_EVERY_MINUTES))
    worker = render_service_worker("0123456789ab")
    assert f"const RUN_MINUTE = {RUN_MINUTE_UTC};" in worker
    assert f"const RUN_EVERY_MINUTES = {RUN_EVERY_MINUTES};" in worker


def test_the_start_url_names_the_icon_design():
    # Firefox Android names the home-screen shortcut by start_url and never changes the icon of a shortcut it made:
    # a new icon design needs a new start_url too (docs/frontend.md). "../" and "../index.html" were the old ones.
    manifest = json.loads((STATIC / "manifest.webmanifest").read_text())
    design = re.fullmatch(r"icons/icon-(\w+)\.svg", manifest["icons"][0]["src"]).group(1)
    assert all(design in icon["src"] for icon in manifest["icons"])
    assert manifest["start_url"] == f"../index.html?icon={design}"
    # sw.js saves a page without its query, so the start_url opens offline from the precached index.html.
    assert "index.html" in [p.file for p in PAGES]
    assert 'url.search = "";' in render_service_worker("0123456789ab")


def test_the_manifest_colours_are_the_page_colour():
    # One colour, --color-bg of design.css: the browser bar (base.html.j2 reads it), the installed app's bar and
    # splash screen (the manifest is a static file, so this test keeps it equal).
    manifest = json.loads((STATIC / "manifest.webmanifest").read_text())
    assert manifest["theme_color"] == manifest["background_color"] == COLOURS["bg"]
