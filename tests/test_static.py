"""The committed browser files: the ECharts custom build (scripts/build_echarts.sh) and the script that loads it."""

import gzip

from mriaka.build import STATIC

VENDOR = STATIC / "vendor"
ECHARTS = VENDOR / "echarts.min.js"

# The custom build is 198 KB gzip (measured 2026-12-04; the full echarts.common.min.js is 240 KB). The limit fails
# the test when a new part or version makes the phone download much more, so the change is a decision, not an
# accident.
ECHARTS_GZIP_LIMIT = 210_000


def test_echarts_build_is_below_the_size_limit():
    assert len(gzip.compress(ECHARTS.read_bytes(), compresslevel=9)) < ECHARTS_GZIP_LIMIT
