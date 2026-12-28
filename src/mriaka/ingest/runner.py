"""The scheduled run: pick the sources that are due, run each one, survive the failure of one.

Due rule ("last slot", decision 2026-12-04). Every schedule has slots, the moments when it should run:
- every_run: every run (the "now" sources; the Worker's cron alone sets how often, now every 20 minutes);
- hourly: the start of every hour;
- daily: every day at [schedules] daily_hour_utc;
- monthly: every month on monthly_day at daily_hour_utc.
A source is due when its last success is before its newest slot that is not in the future. So a run that GitHub
delays or drops is caught up by the next run: if the 06:17 run is dropped, the 07:17 run still sees that the daily
sources have not run since today 06:00. ("If the load is sufficiently high enough, some queued jobs may be
dropped." - GitHub Actions docs, "schedule" event.)

State: data/raw/_runs.json = {source: time of its last success, UTC}. It lives next to the raw data, so it is saved
in the `data` branch together with the data it describes. The problems of the last two weeks are in _problems.json
(problems.py).
"""

from __future__ import annotations

import json
import time
import traceback
from collections import Counter
from datetime import UTC, datetime, timedelta
from importlib import import_module
from pathlib import Path
from typing import Any, cast

from mriaka.config import SCHEDULES
from mriaka.ingest import problems
from mriaka.ingest.http import take_problems
from mriaka.ingest.sources import Source
from mriaka.ingest.storage import atomic_write

SOURCES_PACKAGE = "mriaka.ingest.sources"
RUNS_FILE = "_runs.json"
# The sources the site needs from every run; when all of them fail, the run is red.
FAST_SCHEDULES = ("every_run", "hourly")
# After this long no other source starts; it stays due for the next run. The job is stopped at 20 minutes
# (pipeline.yml), and then nothing of the run would be saved or shown: when a provider is down, each of its sources
# waits for its own retries.
RUN_BUDGET_S = 600.0


def last_slot(schedule: str, now: datetime, schedules: dict[str, int]) -> datetime:
    """The newest moment <= now when a source with this schedule should run."""
    hour = schedules["daily_hour_utc"]
    if schedule == "every_run":
        return now
    if schedule == "hourly":
        return now.replace(minute=0, second=0, microsecond=0)
    if schedule == "daily":
        slot = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        return slot if slot <= now else slot - timedelta(days=1)
    if schedule == "monthly":
        day = schedules["monthly_day"]
        if not 1 <= day <= 28:  # every month has this day
            raise ValueError(f"[schedules] monthly_day must be 1..28, not {day}")
        slot = now.replace(day=day, hour=hour, minute=0, second=0, microsecond=0)
        if slot > now:  # this month's slot is still ahead: the newest one was last month
            year, month = (now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12)
            slot = slot.replace(year=year, month=month)
        return slot
    raise ValueError(f"unknown schedule {schedule!r}, expected one of {SCHEDULES}")


def is_due(last_success: datetime | None, slot: datetime) -> bool:
    return last_success is None or last_success < slot


def runs_path(raw_root: Path) -> Path:
    return Path(raw_root) / RUNS_FILE


def load_runs(raw_root: Path) -> dict[str, datetime]:
    """The last success of every source; {} before the first run."""
    path = runs_path(raw_root)
    if not path.exists():
        return {}
    return {name: datetime.fromisoformat(value) for name, value in json.loads(path.read_text()).items()}


def save_runs(raw_root: Path, runs: dict[str, datetime]) -> Path:
    text = json.dumps({name: t.isoformat() for name, t in sorted(runs.items())}, indent=2) + "\n"
    return atomic_write(runs_path(raw_root), lambda tmp: tmp.write_text(text))


def load_source(name: str) -> Source | None:
    """The module sources/<name>.py, or None when it is not written yet.

    Only a missing sources/<name>.py means "not written yet". Any other import error (a missing package, a syntax
    error inside the module) is raised: it is a broken source, not a missing one, and must not be hidden.
    """
    module_name = f"{SOURCES_PACKAGE}.{name}"
    try:
        return cast(Source, import_module(module_name))
    except ModuleNotFoundError as e:
        if e.name == module_name:
            return None
        raise


def parse_now(text: str | None) -> datetime:
    """--now: an ISO time; without a zone it is UTC. Default: the real time."""
    if text is None:
        return datetime.now(UTC)
    now = datetime.fromisoformat(text)
    return now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)


def run_sources(cfg: dict[str, Any], now: datetime, only: str | None = None, dry_run: bool = False) -> int:
    """Run every due source (or only one, due or not) and return the exit code.

    The "now" and hourly sources go first (what the Now page and the forecast show), then daily, then monthly;
    config order inside each. A failing source is logged and the others still run. The exit code is 1 only when
    every "now" or hourly source that ran failed (the site would have nothing new to show), or when the one source
    asked for with only failed. After RUN_BUDGET_S the remaining sources are left for the next run.
    """
    sources = cfg["sources"]
    raw_root = cfg["storage"]["raw_root"]
    if only is not None and only not in sources:
        raise ValueError(f"unknown source {only!r}; config.toml has {sorted(sources)}")
    names = [only] if only else sorted(sources, key=lambda n: SCHEDULES.index(sources[n]["schedule"]))
    runs = load_runs(raw_root)
    counts: Counter[str] = Counter()
    fast_ran = fast_failed = 0
    results: list[problems.SourceResult] = []
    run_start = time.monotonic()
    mode = " (dry run: nothing is downloaded)" if dry_run else ""
    print(f"run: now={now:%Y-%m-%d %H:%M} UTC{mode}", flush=True)

    for name in names:
        src = sources[name]
        schedule = src["schedule"]
        if not src.get("enabled", True):
            print(f"{name}: disabled in config.toml, skipped", flush=True)
            counts["skipped"] += 1
            continue
        last, slot = runs.get(name), last_slot(schedule, now, cfg["schedules"])
        reason = "never ran" if last is None else f"last success {last:%Y-%m-%d %H:%M} UTC"
        if only is None and not is_due(last, slot):
            print(f"{name}: not due ({schedule}; {reason}, after the last slot {slot:%Y-%m-%d %H:%M})", flush=True)
            counts["not due"] += 1
            continue

        start = time.monotonic()
        if not dry_run and start - run_start > RUN_BUDGET_S:
            text = f"the run already took {start - run_start:.0f} s; {name} stays due for the next run"
            print(f"{name}: deferred, {text}", flush=True)
            results.append(problems.SourceResult(name, "deferred", error=text))
            counts["deferred"] += 1
            continue

        fast = schedule in FAST_SCHEDULES
        take_problems()  # nothing of an earlier source
        try:
            module = load_source(name)
            if module is not None and not dry_run:
                print(f"{name}: running ({schedule}; {reason})", flush=True)
                module.run(cfg)
        # Any error of one source (a failed run or a broken import) is logged; it must not stop the others.
        except Exception as e:  # noqa: BLE001
            took = time.monotonic() - start
            print(f"{name}: ERROR after {took:.1f} s, {type(e).__name__}: {e}", flush=True)
            traceback.print_exc()
            seen = [*take_problems(), f"failed: {type(e).__name__}"]
            results.append(problems.SourceResult(name, "failed", took, seen, f"{type(e).__name__}: {e}"))
            counts["failed"] += 1
            fast_ran += fast
            fast_failed += fast
            continue
        if module is None:
            print(f"{name}: WARNING no module sources/{name}.py yet, skipped", flush=True)
            counts["skipped"] += 1
            continue
        if dry_run:
            print(f"{name}: due ({schedule}; {reason}, slot {slot:%Y-%m-%d %H:%M})", flush=True)
            counts["due"] += 1
            continue
        took = time.monotonic() - start
        print(f"{name}: ok in {took:.1f} s", flush=True)
        results.append(problems.SourceResult(name, "ok", took, take_problems()))
        fast_ran += fast
        runs[name] = now
        save_runs(raw_root, runs)  # after each success: a crash later keeps the earlier successes
        counts["ok"] += 1

    print("run: " + " ".join(f"{k.replace(' ', '_')}={v}" for k, v in sorted(counts.items())), flush=True)
    if not dry_run:
        history = problems.remember(raw_root, now, results)
        problems.report(results, problems.frequent(history, now))
    all_fast_failed = fast_ran > 0 and fast_failed == fast_ran
    return 1 if all_fast_failed or (only is not None and counts["failed"]) else 0
