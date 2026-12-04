"""scripts/push_data_branch.sh: the `data` branch always has exactly one commit; main and the working folder are untouched.

The test runs the real script in a throwaway repository whose remote is a local bare repository (no network).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "push_data_branch.sh"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """A repository on branch main with one commit, data/ ignored, and a bare repository as its remote `origin`."""
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    git(tmp_path, "init", "--quiet", "--bare", str(remote))
    git(tmp_path, "init", "--quiet", "--initial-branch=main", str(work))
    git(work, "config", "user.name", "Test")
    git(work, "config", "user.email", "test@example.com")
    (work / ".gitignore").write_text("data/\n")
    git(work, "add", ".gitignore")
    git(work, "commit", "--quiet", "-m", "main")
    git(work, "remote", "add", "origin", str(remote))
    raw = work / "data" / "raw" / "source=demo" / "year=2024"
    raw.mkdir(parents=True)
    (raw / "data.parquet").write_bytes(b"version 1")
    (work / "data" / "raw" / "_runs.json").write_text("{}\n")
    return work, remote


def push(work: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(SCRIPT)], cwd=work, check=True, capture_output=True, text=True)


def test_the_data_branch_holds_the_raw_files_at_its_root(repo):
    work, remote = repo
    push(work)
    files = git(remote, "ls-tree", "-r", "--name-only", "data").splitlines()
    assert files == ["_runs.json", "source=demo/year=2024/data.parquet"]
    assert git(remote, "rev-list", "--count", "data") == "1"


def test_main_the_index_and_the_working_folder_are_not_touched(repo):
    work, _ = repo
    head, status = git(work, "rev-parse", "HEAD"), git(work, "status", "--porcelain")
    push(work)
    assert git(work, "branch", "--show-current") == "main"
    assert git(work, "rev-parse", "HEAD") == head
    assert git(work, "status", "--porcelain") == status
    assert git(work, "branch", "--list", "data") == ""  # no local branch was created
