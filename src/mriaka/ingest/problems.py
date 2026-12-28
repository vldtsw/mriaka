"""What went wrong in the runs: a history of two weeks, and what GitHub Actions shows about one run.

One retry is normal. The same source with problems in many runs is not, but no single log shows it, and the logs of
the runs are not kept together. So every problem goes to data/raw/_problems.json, which travels on the `data` branch
like _runs.json. A source with problems in FREQUENT_RUNS runs within FREQUENT_WITHIN gets its own warning.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from mriaka.ingest.storage import atomic_write

PROBLEMS_FILE = "_problems.json"
KEEP = timedelta(days=14)
FREQUENT_RUNS = 3
FREQUENT_WITHIN = timedelta(hours=24)


@dataclass
class SourceResult:
    """One source in one run."""

    name: str
    result: str  # "ok", "failed" or "deferred"
    seconds: float = 0.0
    problems: list[str] = field(default_factory=list)  # http.take_problems(), and the error that ended it
    error: str = ""


def load(raw_root: Path) -> list[dict[str, str]]:
    """[{"run": ISO time, "source": ..., "problem": ...}], oldest first; [] before the first problem."""
    path = Path(raw_root) / PROBLEMS_FILE
    history: list[dict[str, str]] = json.loads(path.read_text()) if path.exists() else []
    return history


def remember(raw_root: Path, now: datetime, results: list[SourceResult]) -> list[dict[str, str]]:
    """Add this run's problems, drop those older than KEEP, and return the history."""
    old = load(raw_root)
    history = [p for p in old if datetime.fromisoformat(p["run"]) > now - KEEP]
    history += [{"run": now.isoformat(), "source": r.name, "problem": p} for r in results for p in r.problems]
    if history != old:
        text = json.dumps(history, indent=1) + "\n"
        atomic_write(Path(raw_root) / PROBLEMS_FILE, lambda tmp: tmp.write_text(text))
    return history


def frequent(history: list[dict[str, str]], now: datetime) -> dict[str, str]:
    """{source: "problems in 4 runs in the last 24 h (ConnectTimeout ×5, HTTP 503)"} for the sources over the limit."""
    recent = [p for p in history if datetime.fromisoformat(p["run"]) > now - FREQUENT_WITHIN]
    found = {}
    for source in sorted({p["source"] for p in recent}):
        own = [p for p in recent if p["source"] == source]
        runs = len({p["run"] for p in own})
        if runs >= FREQUENT_RUNS:
            kinds = _count([p["problem"] for p in own])
            hours = FREQUENT_WITHIN / timedelta(hours=1)
            found[source] = f"problems in {runs} runs in the last {hours:.0f} h ({kinds})"
    return found


def _count(found: list[str]) -> str:
    """["HTTP 503", "ConnectTimeout", "ConnectTimeout"] -> "ConnectTimeout ×2, HTTP 503"."""
    return ", ".join(f"{kind} ×{n}" if n > 1 else kind for kind, n in Counter(found).most_common())


def report(results: list[SourceResult], often: dict[str, str]) -> None:
    """Print the problems of the run. In GitHub Actions they are annotations (shown on the run's page, without opening
    the log), and the run's summary gets a table of every source that ran."""
    for r in results:
        if r.result == "failed":
            _say("error", f"{r.name} failed", r.error)
        elif r.result == "deferred":
            _say("warning", f"{r.name} deferred", r.error)
        elif r.problems:
            _say("warning", f"{r.name} had problems", f"{_count(r.problems)}; ok in the end, {r.seconds:.0f} s")
    for source, text in often.items():
        _say("warning", f"{source}: frequent problems", text)

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and results:
        rows = [f"| {r.name} | {r.result} | {r.seconds:.1f} s | {_count(r.problems) or '–'} |" for r in results]
        lines = ["### Ingest", "", "| Source | Result | Time | Problems |", "|---|---|---|---|", *rows]
        lines += ["", *(f"- **{source}**: {text}" for source, text in often.items())]
        with Path(summary).open("a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def _say(level: str, title: str, text: str) -> None:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        # An annotation is one line: GitHub reads %25, %0D and %0A back as %, CR and LF.
        text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::{level} title={title.replace(':', '')}::{text}", flush=True)
    else:
        print(f"{level.upper()} {title}: {text}", flush=True)
