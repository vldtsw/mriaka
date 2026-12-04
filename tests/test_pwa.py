"""The PWA: the web app manifest, the icons, and the service worker that build.py writes (site/sw.js)."""

import re
from pathlib import Path

from mriaka.build import (
    PRECACHE_STATIC,
    RUN_MINUTE_UTC,
    STATIC,
    render_service_worker,
)

ROOT = Path(__file__).resolve().parents[1]


def test_every_precached_static_file_exists():
    # app.css is written by scripts/tailwind.sh after build.py, so it is not in src/mriaka/static/.
    for url in PRECACHE_STATIC:
        if url != "static/app.css":
            assert (STATIC / url.removeprefix("static/")).exists(), url


def test_service_worker_run_minute_matches_the_cloudflare_cron():
    # The worker shows a saved page at once until the next run; a wrong minute would show old pages without an error.
    cron = re.search(r'Cron Trigger: "(\d+) \* \* \* \*"', (ROOT / "trigger" / "worker.js").read_text()).group(1)
    assert int(cron) == RUN_MINUTE_UTC
    assert f"const RUN_MINUTE = {RUN_MINUTE_UTC};" in render_service_worker("0123456789ab")
