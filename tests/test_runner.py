"""runner: the due rule (last slot, catch-up), finding source modules by name, failures and the exit code."""

from __future__ import annotations

import sys
import types
from datetime import UTC, datetime
from pathlib import Path

import pytest

from mriaka.config import load_config
from mriaka.ingest import runner

ROOT = Path(__file__).resolve().parents[1]
SCHEDULES = {"daily_hour_utc": 6, "monthly_day": 6}


def t(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


@pytest.mark.parametrize(
    ("schedule", "now", "last", "due"),
    [
        # 05:17 -> hourly only; 06:17 on the 6th -> all three; 06:17 on the 7th -> no monthly.
        ("hourly", "2026-12-08 05:17", "2026-12-08 04:17", True),
        ("daily", "2026-12-08 05:17", "2026-12-07 06:17", False),
        ("monthly", "2026-12-08 05:17", "2026-12-06 06:17", False),
        ("daily", "2026-12-06 06:17", "2026-12-05 06:17", True),
        ("monthly", "2026-12-06 06:17", "2026-11-06 06:17", True),
        ("daily", "2026-12-07 06:17", "2026-12-06 06:17", True),
        ("monthly", "2026-12-07 06:17", "2026-12-06 06:17", False),
        # Catch-up: GitHub dropped the 06:17 run, so the 07:17 run does the daily sources; 08:17 has nothing left.
        ("daily", "2026-12-08 07:17", "2026-12-07 06:17", True),
        ("daily", "2026-12-08 08:17", "2026-12-08 07:17", False),
        # A second run in the same hour does not download the hourly sources again.
        ("hourly", "2026-12-08 09:45", "2026-12-08 09:17", False),
        ("hourly", "2026-12-08 10:17", "2026-12-08 09:17", True),
        # Across the new year: before 6 January the newest monthly slot is 6 December.
        ("monthly", "2027-01-03 06:17", "2026-12-06 06:17", False),
        ("monthly", "2027-01-06 05:17", "2026-12-06 06:17", False),
        ("monthly", "2027-01-06 06:17", "2026-12-06 06:17", True),
        # The first run ever: everything is due.
        ("monthly", "2026-12-08 05:17", None, True),
    ],
)
def test_due_rule(schedule, now, last, due):
    slot = runner.last_slot(schedule, t(now), SCHEDULES)
    assert runner.is_due(t(last) if last else None, slot) is due


def test_last_slot_values():
    assert runner.last_slot("hourly", t("2026-12-08 09:45:12"), SCHEDULES) == t("2026-12-08 09:00")
    assert runner.last_slot("daily", t("2026-12-08 05:59"), SCHEDULES) == t("2026-12-07 06:00")
    assert runner.last_slot("monthly", t("2027-01-03 12:00"), SCHEDULES) == t("2026-12-06 06:00")


def test_monthly_day_after_28_fails():
    with pytest.raises(ValueError, match="1..28"):
        runner.last_slot("monthly", t("2026-12-08 06:17"), {"daily_hour_utc": 6, "monthly_day": 31})


def test_parse_now():
    assert runner.parse_now("2026-12-06T06:17") == t("2026-12-06 06:17")  # no zone = UTC
    assert runner.parse_now("2026-12-06T08:17+02:00") == t("2026-12-06 06:17")


# --- run_sources with fake source modules ------------------------------------------------------------------------


@pytest.fixture
def calls():
    return []


def fake_source(monkeypatch, calls, name: str, error: Exception | None = None) -> None:
    """Put a module sources/<name>.py into sys.modules, so load_source finds it; its run records the call."""
    module = types.ModuleType(f"{runner.SOURCES_PACKAGE}.{name}")

    def run(cfg):
        calls.append(name)
        if error:
            raise error

    module.run = run
    monkeypatch.setitem(sys.modules, module.__name__, module)


def make_cfg(tmp_path, **sources) -> dict:
    """sources: name -> schedule, or name -> dict of settings."""
    return {
        "storage": {"raw_root": tmp_path},
        "schedules": SCHEDULES,
        "sources": {n: s if isinstance(s, dict) else {"schedule": s} for n, s in sources.items()},
    }


def test_runs_hourly_first_and_records_each_success(tmp_path, monkeypatch, calls):
    for name in ("fake_monthly", "fake_daily", "fake_hourly"):
        fake_source(monkeypatch, calls, name)
    cfg = make_cfg(tmp_path, fake_monthly="monthly", fake_daily="daily", fake_hourly="hourly")

    assert runner.run_sources(cfg, t("2026-12-06 06:17")) == 0
    assert calls == ["fake_hourly", "fake_daily", "fake_monthly"]
    assert runner.load_runs(tmp_path) == dict.fromkeys(calls, t("2026-12-06 06:17"))

    calls.clear()  # 07:17 the same day: only the hourly source is due
    runner.run_sources(cfg, t("2026-12-06 07:17"))
    assert calls == ["fake_hourly"]


def test_one_failure_does_not_stop_the_others(tmp_path, monkeypatch, calls, capsys):
    fake_source(monkeypatch, calls, "fake_a", error=RuntimeError("HTTP 503"))
    fake_source(monkeypatch, calls, "fake_b")
    cfg = make_cfg(tmp_path, fake_a="hourly", fake_b="hourly")

    assert runner.run_sources(cfg, t("2026-12-06 06:17")) == 0  # one forecast source still worked
    assert calls == ["fake_a", "fake_b"]
    assert "fake_a: ERROR RuntimeError: HTTP 503" in capsys.readouterr().out
    assert set(runner.load_runs(tmp_path)) == {"fake_b"}  # a failed source stays due for the next run


def test_exit_code_1_when_every_hourly_source_failed(tmp_path, monkeypatch, calls):
    fake_source(monkeypatch, calls, "fake_a", error=RuntimeError("down"))
    fake_source(monkeypatch, calls, "fake_b", error=RuntimeError("down"))
    fake_source(monkeypatch, calls, "fake_daily")
    cfg = make_cfg(tmp_path, fake_a="hourly", fake_b="hourly", fake_daily="daily")

    assert runner.run_sources(cfg, t("2026-12-06 06:17")) == 1
    assert calls == ["fake_a", "fake_b", "fake_daily"]  # the daily source still ran


def test_a_source_without_a_module_is_skipped(tmp_path, monkeypatch, calls, capsys):
    fake_source(monkeypatch, calls, "fake_a")
    cfg = make_cfg(tmp_path, not_written_yet="hourly", fake_a="hourly")

    assert runner.run_sources(cfg, t("2026-12-06 06:17")) == 0
    assert "not_written_yet: WARNING no module sources/not_written_yet.py yet, skipped" in capsys.readouterr().out


def test_a_broken_import_is_a_failure_not_a_skip(tmp_path, monkeypatch, capsys):
    real_import = runner.import_module

    def import_module(name):
        if name.endswith(".fake_broken"):  # the module exists, but it imports a package that is not installed
            raise ModuleNotFoundError("No module named 'not_installed'", name="not_installed")
        return real_import(name)

    monkeypatch.setattr(runner, "import_module", import_module)
    cfg = make_cfg(tmp_path, fake_broken="hourly")

    assert runner.run_sources(cfg, t("2026-12-06 06:17")) == 1
    assert "fake_broken: ERROR ModuleNotFoundError" in capsys.readouterr().out


def test_dry_run_downloads_nothing_and_writes_no_state(tmp_path, monkeypatch, calls, capsys):
    fake_source(monkeypatch, calls, "fake_a")
    cfg = make_cfg(tmp_path, fake_a="hourly")

    assert runner.run_sources(cfg, t("2026-12-06 06:17"), dry_run=True) == 0
    assert calls == []
    assert not runner.runs_path(tmp_path).exists()
    assert "fake_a: due (hourly; never ran" in capsys.readouterr().out


def test_only_runs_one_source_even_if_not_due(tmp_path, monkeypatch, calls):
    fake_source(monkeypatch, calls, "fake_a")
    fake_source(monkeypatch, calls, "fake_daily")
    cfg = make_cfg(tmp_path, fake_a="hourly", fake_daily="daily")
    runner.save_runs(tmp_path, {"fake_daily": t("2026-12-06 06:17")})

    runner.run_sources(cfg, t("2026-12-06 07:17"), only="fake_daily")
    assert calls == ["fake_daily"]


def test_only_a_failing_source_gives_exit_code_1(tmp_path, monkeypatch, calls):
    fake_source(monkeypatch, calls, "fake_daily", error=RuntimeError("down"))
    cfg = make_cfg(tmp_path, fake_daily="daily")
    assert runner.run_sources(cfg, t("2026-12-06 06:17"), only="fake_daily") == 1


def test_a_disabled_source_is_skipped(tmp_path, monkeypatch, calls):
    fake_source(monkeypatch, calls, "fake_a")
    cfg = make_cfg(tmp_path, fake_a={"schedule": "hourly", "enabled": False})
    runner.run_sources(cfg, t("2026-12-06 06:17"))
    assert calls == []


def test_the_real_config_at_06_17_on_the_6th(tmp_path, capsys):
    cfg = load_config(ROOT / "config.toml")
    cfg["storage"]["raw_root"] = tmp_path  # no _runs.json: no source ran before

    runner.run_sources(cfg, t("2026-12-06 06:17"), dry_run=True)
    due = [line.split(":")[0] for line in capsys.readouterr().out.splitlines() if ": due (" in line]
    assert due == [
        "open_meteo_forecast",
        "open_meteo_current",
        "met_norway",
        "open_meteo_archive",
        "open_meteo_ensemble",
        "open_meteo_seasonal_ec46",
        "nasa_power",
        "noaa_ghcnh",
        "open_meteo_seasonal_seas5",
        "noaa_ghcnd",
        "cgo",
    ]
