"""The PWA: the web app manifest, the icons, and the service worker that build.py writes (site/sw.js)."""

from mriaka.build import (
    PRECACHE_STATIC,
    STATIC,
)


def test_every_precached_static_file_exists():
    # app.css is written by scripts/tailwind.sh after build.py, so it is not in src/mriaka/static/.
    for url in PRECACHE_STATIC:
        if url != "static/app.css":
            assert (STATIC / url.removeprefix("static/")).exists(), url
