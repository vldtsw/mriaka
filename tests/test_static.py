"""The committed browser files: the ECharts custom build (scripts/build_echarts.sh) and the script that loads it."""

import gzip

from mriaka.build import STATIC

VENDOR = STATIC / "vendor"
ECHARTS = VENDOR / "echarts.min.js"

# The custom build is 198 KB gzip (measured 2026-12-04; the full echarts.common.min.js is 240 KB). The limit fails
# the test when a new part or version makes the phone download much more, so the change is a decision, not an
# accident.
ECHARTS_GZIP_LIMIT = 210_000


def test_echarts_build_starts_with_its_header():
    head = ECHARTS.read_text(encoding="utf-8")[:600]

    assert head.startswith("/*! ECharts 6.1.0 custom build")
    assert "built by scripts/build_echarts.sh" in head
    assert "Apache-2.0" in head


def test_echarts_build_is_below_the_size_limit():
    assert len(gzip.compress(ECHARTS.read_bytes(), compresslevel=9)) < ECHARTS_GZIP_LIMIT


def test_echarts_licences_travel_with_the_build():
    for name in ("LICENSE-echarts", "NOTICE-echarts", "LICENSE-d3", "LICENSE-zrender", "LICENSE-tslib"):
        assert (VENDOR / name).stat().st_size > 0, name


def test_charts_js_loads_the_vendor_build():
    script = (STATIC / "charts.js").read_text(encoding="utf-8")

    assert '"static/vendor/echarts.min.js"' in script
    assert "[data-chart]" in script


def test_every_page_loads_charts_js():
    base = (STATIC.parent / "templates" / "base.html.j2").read_text(encoding="utf-8")

    assert '<script src="static/charts.js" defer></script>' in base
