"""nasa_power: fill values, a parameter that does not exist yet, whole-year requests and the daily refresh."""

from __future__ import annotations

import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import polars as pl
import pytest
import respx

from mriaka.config import load_config
from mriaka.ingest.sources import nasa_power as src
from mriaka.ingest.storage import read_partition

ROOT = Path(__file__).resolve().parents[1]
# A real answer saved on 2026-12-04 for 2026-11-26..12-04 with the config's 9 parameters: the last 3 days are the
# fill value -999 in every parameter (lag), and solar radiation is -999 also on 11-30 and 12-01 (it lags longer).
PAYLOAD = json.loads((ROOT / "tests/fixtures/nasa_power_2026-11-26_2026-12-04.json").read_text())
INGESTED = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(src.time, "sleep", lambda s: None)


@pytest.fixture
def cfg(tmp_path):
    c = load_config(ROOT / "config.toml")
    c["storage"]["raw_root"] = tmp_path
    return c


def test_to_frame_of_a_real_response(cfg):
    df = src.to_frame(PAYLOAD, cfg, INGESTED)
    assert df.schema == pl.Schema(src.schema(cfg["sources"][src.NAME]["parameters"]))
    assert df["date"].to_list() == [date(2026, 11, d) for d in range(26, 31)] + [date(2026, 12, 1)]  # 3 days dropped
    first = df.row(0, named=True)
    assert (first["T2M"], first["PS"], first["ALLSKY_SFC_SW_DWN"]) == (-1.59, 100.68, 0.845)
    assert (first["time_standard"], first["request_sources"], first["api_version"]) == (
        "LST",
        "GEOSIT,FLASHFLUX,POWER",
        "v2.10.5",
    )
    assert (first["latitude"], first["longitude"], first["ingested_at"]) == (50.45, 30.52, INGESTED)


def test_the_fill_value_becomes_null(cfg):
    df = src.to_frame(PAYLOAD, cfg, INGESTED)
    assert df.filter(pl.col("date") >= date(2026, 11, 30))["ALLSKY_SFC_SW_DWN"].to_list() == [None, None]
    assert (df.select(pl.exclude("date").cast(pl.String, strict=False)) == "-999.0").sum().sum_horizontal()[0] == 0


def test_an_explained_missing_parameter_is_a_null_column(cfg, capsys):
    # Before 1984 the API leaves out solar radiation and says why in messages (curl 2026-12-04, 1983-01-01..03).
    payload = copy.deepcopy(PAYLOAD)
    del payload["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"]
    payload["messages"] = ["The radiation parameter(s) for times prior to 1984-1-1 are removed; ..."]
    df = src.to_frame(payload, cfg, INGESTED)
    assert df["ALLSKY_SFC_SW_DWN"].null_count() == df.height == 6
    assert "WARNING no ['ALLSKY_SFC_SW_DWN']" in capsys.readouterr().out


def test_an_unexplained_missing_parameter_fails(cfg):
    payload = copy.deepcopy(PAYLOAD)
    del payload["properties"]["parameter"]["T2M"]
    with pytest.raises(ValueError, match="missing"):
        src.to_frame(payload, cfg, INGESTED)


def test_only_fill_values_fails(cfg):
    payload = copy.deepcopy(PAYLOAD)
    for values in payload["properties"]["parameter"].values():
        values.update(dict.fromkeys(values, -999.0))
    with pytest.raises(ValueError, match="no data"):
        src.to_frame(payload, cfg, INGESTED)


@respx.mock
def test_run_downloads_the_touched_years_whole_and_is_idempotent(cfg):
    route = respx.get(cfg["sources"][src.NAME]["url"]).mock(return_value=httpx.Response(200, json=PAYLOAD))
    for _ in range(2):
        paths = src.run(cfg, today=date(2026, 12, 4))
    assert [p.parent.name for p in paths] == ["year=2026"]
    assert read_partition(cfg["storage"]["raw_root"], src.NAME, 2026).height == 6
    params = route.calls.last.request.url.params
    assert (params["start"], params["end"]) == ("20260101", "20261204")  # the whole year up to today
    assert (params["community"], params["format"]) == ("RE", "JSON")


def answer_for_the_requested_year(request: httpx.Request) -> httpx.Response:
    """The fixture, moved to the year of the request."""
    year = request.url.params["start"][:4]
    payload = copy.deepcopy(PAYLOAD)
    for name, values in payload["properties"]["parameter"].items():
        payload["properties"]["parameter"][name] = {year + day[4:]: v for day, v in values.items()}
    return httpx.Response(200, json=payload)


@respx.mock
def test_run_in_early_january_downloads_two_years(cfg):
    route = respx.get(cfg["sources"][src.NAME]["url"]).mock(side_effect=answer_for_the_requested_year)
    src.run(cfg, today=date(2027, 1, 10))
    ranges = [(c.request.url.params["start"], c.request.url.params["end"]) for c in route.calls]
    assert ranges == [("20260101", "20261231"), ("20270101", "20270110")]


@respx.mock
def test_backfill_starts_at_start_date(cfg):
    route = respx.get(cfg["sources"][src.NAME]["url"]).mock(side_effect=answer_for_the_requested_year)
    src.backfill(cfg, 1979, 1982)
    assert [c.request.url.params["start"] for c in route.calls] == ["19810101", "19820101"]


@respx.mock
def test_in_february_december_is_still_refreshed(cfg):
    # MERRA-2 replaces GEOS-IT ~1-2 months later: December must still be downloaded again in mid-February.
    route = respx.get(cfg["sources"][src.NAME]["url"]).mock(side_effect=answer_for_the_requested_year)
    src.run(cfg, today=date(2027, 2, 20))
    assert [c.request.url.params["start"] for c in route.calls] == ["20260101", "20270101"]


@respx.mock
def test_days_of_another_year_fail(cfg):
    respx.get(cfg["sources"][src.NAME]["url"]).mock(return_value=httpx.Response(200, json=PAYLOAD))  # 2026 days
    with pytest.raises(ValueError, match="other years"):
        src.run(cfg, today=date(2027, 2, 20))
