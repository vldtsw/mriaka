"""The PWA: the web app manifest, the icons, and the service worker that build.py writes (site/sw.js)."""

import json
import re
import struct
from pathlib import Path

import pytest

import mriaka.build
from mriaka.build import (
    PAGES,
    PRECACHE_STATIC,
    RUN_MINUTE_UTC,
    SERVICE_WORKER,
    STATIC,
    TEMPLATES,
    build_site,
    code_version,
    render_service_worker,
)
from mriaka.config import load_config

MANIFEST = STATIC / "manifest.webmanifest"
ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config.toml"


def png_size(path):
    """(width, height) from the PNG header: the IHDR chunk is always first, at byte 16."""
    head = path.read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", head[16:24])


def test_manifest_has_what_an_install_needs():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

    assert manifest["name"] and manifest["short_name"]
    assert manifest["display"] == "standalone"
    # The manifest is in static/, the site one folder up: relative URLs keep the site working in its folder
    # (…github.io/mriaka/).
    assert manifest["start_url"] == manifest["scope"] == "../"
    purposes = {icon["purpose"] for icon in manifest["icons"]}
    assert purposes == {"any", "maskable"}


def test_every_manifest_icon_exists_with_its_size():
    for icon in json.loads(MANIFEST.read_text(encoding="utf-8"))["icons"]:
        path = MANIFEST.parent / icon["src"]
        assert path.exists(), icon["src"]
        if icon["type"] == "image/png":
            width, height = icon["sizes"].split("x")
            assert png_size(path) == (int(width), int(height)), icon["src"]


def test_apple_touch_icon_is_180_px():
    assert png_size(STATIC / "icons" / "apple-touch-icon.png") == (180, 180)


def test_base_template_links_the_manifest_and_loads_pwa_js():
    base = (TEMPLATES / "base.html.j2").read_text(encoding="utf-8")

    assert '<link rel="manifest" href="static/manifest.webmanifest">' in base
    assert '<script src="static/pwa.js" defer></script>' in base
    assert 'id="offline-note"' in base


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.file)
def test_every_page_extends_the_base_template(page):
    assert '{% extends "base.html.j2" %}' in (TEMPLATES / page.template).read_text(encoding="utf-8")


def test_pwa_js_registers_the_worker_relative_to_the_page():
    script = (STATIC / "pwa.js").read_text(encoding="utf-8")

    assert 'register("sw.js")' in script


def test_every_precached_static_file_exists():
    # app.css is written by scripts/tailwind.sh after build.py, so it is not in src/mriaka/static/.
    for url in PRECACHE_STATIC:
        if url != "static/app.css":
            assert (STATIC / url.removeprefix("static/")).exists(), url


def test_code_version_is_stable_and_follows_the_code(tmp_path):
    folder = tmp_path / "static"
    folder.mkdir()
    (folder / "a.js").write_text("one")

    first = code_version((folder,))

    assert re.fullmatch(r"[0-9a-f]{12}", first)
    assert code_version((folder,)) == first
    (folder / "a.js").write_text("two")
    assert code_version((folder,)) != first
    (folder / "a.js").write_text("one")
    (folder / "b.js").write_text("")  # a new file changes it too
    assert code_version((folder,)) != first


def test_service_worker_names_its_cache_and_precaches_every_page():
    worker = render_service_worker("0123456789ab")

    assert 'const CACHE = "mriaka-0123456789ab";' in worker
    precache = json.loads(re.search(r"const PRECACHE = (\[.*?\]);", worker).group(1))
    assert precache[0] == "./"  # the browser asks for the folder, not for index.html
    assert set(precache) >= {page.file for page in PAGES} | set(PRECACHE_STATIC)
    assert "static/vendor/echarts.min.js" not in precache


def test_service_worker_leaves_the_dbt_docs_alone():
    worker = render_service_worker("0123456789ab")

    assert 'const DOCS_PATH = new URL("docs/", self.registration.scope).pathname;' in worker
    assert "if (url.pathname.startsWith(DOCS_PATH)) return;" in worker


def test_build_site_writes_the_service_worker_at_the_site_root(tmp_path, monkeypatch):
    monkeypatch.setattr(mriaka.build, "PAGES", [])  # only the worker and the static files
    (tmp_path / "data").mkdir()

    written = build_site(load_config(CONFIG) | {"storage": {"site_root": str(tmp_path)}})

    worker = tmp_path / SERVICE_WORKER
    assert worker in written
    assert f'"mriaka-{code_version()}"' in worker.read_text(encoding="utf-8")
    assert (tmp_path / "static" / "manifest.webmanifest").exists()


def test_service_worker_run_minute_matches_the_cloudflare_cron():
    cron = re.search(r'Cron Trigger: "(\d+) \* \* \* \*"', (ROOT / "trigger" / "worker.js").read_text()).group(1)
    assert int(cron) == RUN_MINUTE_UTC
    assert f"const RUN_MINUTE = {RUN_MINUTE_UTC};" in render_service_worker("0123456789ab")


def test_service_worker_uses_navigation_preload_and_asks_the_server_for_pages():
    worker = render_service_worker("0123456789ab")

    assert "if (self.registration.navigationPreload) await self.registration.navigationPreload.enable();" in worker
    assert "await event.preloadResponse" in worker
    assert '{ cache: "no-cache", redirect: "manual", credentials: "same-origin" }' in worker
