#!/usr/bin/env bash
# Replace the `data` branch with ONE new commit that holds the raw files (data/raw at the root of the branch).
#
# The commit has no parent, and the push is forced, so the branch never has more than one commit: the history of
# the raw data does not grow with every hourly run (decision 2026-12-04). The commit is built with git plumbing
# (a temporary index + write-tree + commit-tree), so the working folder, the index and the current branch are
# never touched. GitHub Actions checks the branch out into data/raw again at the start of the next run.
#
# Usage, from the repository root:  scripts/push_data_branch.sh [RAW_DIR]     (default: data/raw)
# Environment: REMOTE (default: origin).
set -euo pipefail

raw_dir="${1:-data/raw}"
remote="${REMOTE:-origin}"
branch="data"  # fixed on purpose: this script must never force-push any other branch

if [ ! -d "$raw_dir" ] || [ -z "$(ls -A "$raw_dir")" ]; then
    echo "push_data_branch: $raw_dir is missing or empty; nothing pushed" >&2
    exit 1
fi

git_dir="$(git rev-parse --absolute-git-dir)"
index="$(mktemp)"
rm -f "$index"  # git needs a missing or a valid index file; an empty file is not valid
trap 'rm -f "$index"' EXIT

# Stage every file under raw_dir into the temporary index, relative to raw_dir (so it becomes the branch root).
# --force: data/ is in .gitignore on main. Temporary files of an interrupted write (*.tmp) are left out.
(cd "$raw_dir" && GIT_DIR="$git_dir" GIT_WORK_TREE=. GIT_INDEX_FILE="$index" git add --all --force -- . ':(exclude)*.tmp')
tree="$(GIT_DIR="$git_dir" GIT_INDEX_FILE="$index" git write-tree)"
files="$(GIT_DIR="$git_dir" GIT_INDEX_FILE="$index" git ls-files | wc -l | tr -d ' ')"

commit="$(git commit-tree "$tree" -m "Raw data, $(date -u +%Y-%m-%dT%H:%MZ) ($files files)")"
git push --force --quiet "$remote" "$commit:refs/heads/$branch"
echo "push_data_branch: $remote/$branch = ${commit:0:7} ($files files, no parent)"
