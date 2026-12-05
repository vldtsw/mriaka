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


def test_the_start_url_is_a_page_that_works_offline():
    # Firefox Android names the home-screen shortcut by start_url; "../" was the id of the old ones (docs/frontend.md).
    manifest = json.loads((STATIC / "manifest.webmanifest").read_text())
    assert manifest["start_url"] == "../index.html"
    assert "index.html" in [p.file for p in PAGES]  # every page is precached by sw.js


def test_the_manifest_colours_are_the_page_colour():
    # One colour, --color-bg of design.css: the browser bar (base.html.j2 reads it), the installed app's bar and
    # splash screen (the manifest is a static file, so this test keeps it equal).
    manifest = json.loads((STATIC / "manifest.webmanifest").read_text())
    assert manifest["theme_color"] == manifest["background_color"] == COLOURS["bg"]
