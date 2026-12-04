"""runner: the due rule (last slot, catch-up), finding source modules by name, failures and the exit code."""

from __future__ import annotations

import sys
import types
from datetime import UTC, datetime

import pytest

from mriaka.ingest import runner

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
        # every_run (the "now" sources): due on each run of the Worker, :17, :37 and :57.
        ("every_run", "2026-12-08 09:37", "2026-12-08 09:17", True),
        ("every_run", "2026-12-08 09:57", "2026-12-08 09:37", True),
    ],
)
def test_due_rule(schedule, now, last, due):
    slot = runner.last_slot(schedule, t(now), SCHEDULES)
    assert runner.is_due(t(last) if last else None, slot) is due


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


def test_the_runs_between_two_hours_download_only_the_now_sources(tmp_path, monkeypatch, calls):
    for name in ("fake_now", "fake_forecast", "fake_daily"):
        fake_source(monkeypatch, calls, name)
    cfg = make_cfg(tmp_path, fake_forecast="hourly", fake_daily="daily", fake_now="every_run")

    assert runner.run_sources(cfg, t("2026-12-08 09:17")) == 0
    assert calls == ["fake_now", "fake_forecast", "fake_daily"]  # the "now" sources first
    calls.clear()
    for now in ("2026-12-08 09:37", "2026-12-08 09:57"):
        assert runner.run_sources(cfg, t(now)) == 0
    assert calls == ["fake_now", "fake_now"]


def test_exit_code_1_when_every_now_source_failed_between_two_hours(tmp_path, monkeypatch, calls):
    # At :37 only the "now" sources run; when all of them fail, the site has nothing new: the run is red.
    fake_source(monkeypatch, calls, "fake_now", error=RuntimeError("down"))
    fake_source(monkeypatch, calls, "fake_forecast")
    cfg = make_cfg(tmp_path, fake_forecast="hourly", fake_now="every_run")
    runner.save_runs(tmp_path, {"fake_forecast": t("2026-12-08 09:17")})

    assert runner.run_sources(cfg, t("2026-12-08 09:37")) == 1
    assert calls == ["fake_now"]
