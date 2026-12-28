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
        ("hourly", "2026-12-08 05:17", "2026-12-08 04:17", True),
        # Catch-up: GitHub dropped the 06:17 run, so the 07:17 run does the daily sources.
        ("daily", "2026-12-08 07:17", "2026-12-07 06:17", True),
        # A second run in the same hour does not download the hourly sources again.
        ("hourly", "2026-12-08 09:45", "2026-12-08 09:17", False),
        # Across the new year: before 6 January the newest monthly slot is 6 December.
        ("monthly", "2027-01-06 05:17", "2026-12-06 06:17", False),
        ("monthly", "2027-01-06 06:17", "2026-12-06 06:17", True),
        # The first run ever: everything is due.
        ("monthly", "2026-12-08 05:17", None, True),
        # every_run (the "now" sources): due on each run of the Worker, :17, :37 and :57.
        ("every_run", "2026-12-08 09:37", "2026-12-08 09:17", True),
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

    monkeypatch.setattr(module, "run", run, raising=False)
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
    assert "RuntimeError: HTTP 503" in capsys.readouterr().out
    assert set(runner.load_runs(tmp_path)) == {"fake_b"}  # a failed source stays due for the next run


def test_exit_code_1_when_every_hourly_source_failed(tmp_path, monkeypatch, calls):
    fake_source(monkeypatch, calls, "fake_a", error=RuntimeError("down"))
    fake_source(monkeypatch, calls, "fake_b", error=RuntimeError("down"))
    fake_source(monkeypatch, calls, "fake_daily")
    cfg = make_cfg(tmp_path, fake_a="hourly", fake_b="hourly", fake_daily="daily")

    assert runner.run_sources(cfg, t("2026-12-06 06:17")) == 1
    assert calls == ["fake_a", "fake_b", "fake_daily"]  # the daily source still ran


def test_a_long_run_leaves_the_other_sources_for_the_next_one(tmp_path, monkeypatch, calls):
    # Else the job is stopped at 20 minutes, and nothing of the run is saved.
    fake_source(monkeypatch, calls, "fake_a")
    monkeypatch.setattr(runner, "RUN_BUDGET_S", -1.0)
    assert runner.run_sources(make_cfg(tmp_path, fake_a="daily"), t("2026-12-08 06:17")) == 0
    assert calls == []
    assert runner.load_runs(tmp_path) == {}  # still due


def test_problems_in_three_runs_of_a_day_are_frequent(tmp_path, monkeypatch, calls, capsys):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    fake_source(monkeypatch, calls, "fake_a", error=RuntimeError("down"))
    cfg = make_cfg(tmp_path, fake_a="hourly")
    # The first one is too old to count on 8 December.
    for now in ("2026-12-06 09:17", "2026-12-08 07:17", "2026-12-08 08:17"):
        runner.run_sources(cfg, t(now))
    assert "frequent" not in capsys.readouterr().out
    runner.run_sources(cfg, t("2026-12-08 09:17"))
    assert "problems in 3 runs in the last 24 h (failed: RuntimeError ×3)" in capsys.readouterr().out
