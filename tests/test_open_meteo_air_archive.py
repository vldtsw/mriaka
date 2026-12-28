"""open_meteo_air_archive: the scheduled run downloads the years it does not have, then only the 30-day window."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import respx

from mriaka.config import load_config
from mriaka.ingest import open_meteo as om
from mriaka.ingest.sources import open_meteo_air_archive as src
from mriaka.ingest.storage import read_partition

ROOT = Path(__file__).resolve().parents[1]
# A real answer for 2024-04-20 (the birch season), saved on 2026-12-28: 14 variables, domains=cams_europe, GMT.
PAYLOAD = json.loads((ROOT / "tests/fixtures/open_meteo_air_archive_2024-04-20.json").read_text())


def answer(request: httpx.Request) -> httpx.Response:
    """The real day, repeated for every day the request asks for."""
    first, last = (date.fromisoformat(request.url.params[k]) for k in ("start_date", "end_date"))
    days = (last - first).days + 1
    start = datetime.combine(first, datetime.min.time())
    hourly = {name: values * days for name, values in PAYLOAD["hourly"].items()}
    hourly["time"] = [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(days * 24)]
    return httpx.Response(200, json=PAYLOAD | {"hourly": hourly}, headers={"X-RateLimit-Cost": "39"})


@respx.mock
def test_run_downloads_only_the_missing_years_and_adds_no_rows_twice(tmp_path, monkeypatch):
    monkeypatch.setattr(om.time, "sleep", lambda s: None)
    cfg = load_config(ROOT / "config.toml")
    cfg["storage"]["raw_root"] = tmp_path
    cfg["sources"][src.NAME]["start_date"] = "2024-01-01"
    route = respx.get(cfg["sources"][src.NAME]["url"]).mock(side_effect=answer)
    today = date(2026, 1, 10)

    src.run(cfg, today)
    asked = [(c.request.url.params["start_date"], c.request.url.params["end_date"]) for c in route.calls]
    window = ("2025-12-11", "2026-01-09")
    assert asked == [("2024-01-01", "2024-12-31"), ("2025-01-01", "2025-12-31"), ("2026-01-01", "2026-01-09"), window]
    assert route.calls.last.request.url.params["domains"] == "cams_europe"

    src.run(cfg, today)
    assert route.call_count == 5  # only the window again
    assert [read_partition(tmp_path, src.NAME, y).height for y in (2024, 2025, 2026)] == [366 * 24, 365 * 24, 9 * 24]
