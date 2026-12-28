"""uhmi_climuasd: the SEF files of the zip -> one row per reading, with the UTC time and the original value."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from mriaka.config import load_config
from mriaka.ingest.sources import uhmi_climuasd as src

ROOT = Path(__file__).resolve().parents[1]
# Real lines of ClimUAsd-stn.v2.zip: the readings of 1856-01-01, 1871-04-09 and 1871-04-10.
SAMPLE = (ROOT / "tests/fixtures/uhmi_climuasd_v2_sample.zip").read_bytes()


def test_to_frame_of_real_lines():
    cfg = load_config(ROOT / "config.toml")
    df = src.to_frame(SAMPLE, cfg, datetime(2026, 12, 28, tzinfo=UTC))
    assert df.height == 10
    assert df.row(0)[:5] == (datetime(1856, 1, 1, 4, 58, tzinfo=UTC), -6.9, "-5.5R", "7:00AM", date(1856, 1, 1))

    cfg["sources"]["uhmi_climuasd"]["files"] = ["renamed.tsv"]
    with pytest.raises(ValueError, match="not in the archive"):
        src.to_frame(SAMPLE, cfg)
