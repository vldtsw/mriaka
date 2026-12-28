# Architecture

How the data gets from 15 sources to a static site every 20 minutes, at no cost, and why each part is built this way.
The data model is in [data-model.md](data-model.md); the sources are in [sources.md](sources.md).

## Overview

One city means that all data and analytics can be computed in advance: there is no server, only static files on
GitHub Pages. One GitHub Actions workflow ([`pipeline.yml`](../.github/workflows/pipeline.yml)) runs every 20 minutes, at :17, :37
and :57:

```
Cloudflare Worker (cron 17,37,57 * * * *) --workflow_dispatch--> pipeline.yml (one run at a time)
  1. check out the `data` branch       -> data/raw/ (raw Parquet from earlier runs)
  2. ingest the sources that are due   -> data/raw/source=<name>/...
       every run (20 min)    Open-Meteo current, MET Norway (the "now" sources)
       hourly (:17)          Open-Meteo Forecast, air quality now
       daily (06:17 UTC)     Open-Meteo Archive (ERA5), NASA POWER, NOAA GHCNh, EC46, Ensemble GEFS/GEM,
                             the air quality archive
       monthly (the 6th)     ЦГО, SEAS5, NOAA GHCN-Daily and GHCN-Monthly, UHMI ClimUAsd
  3. replace the `data` branch with one new commit
  4. dbt source freshness              -> stale sources become warnings on the page
  5. dbt build from zero               -> data/mriaka.duckdb (staging -> normalized -> consensus -> marts + tests)
  6. dbt docs generate --static        -> site/docs/index.html
  7. export (marts -> JSON), build (Jinja2 -> HTML), Tailwind (CSS), build --measure (How it works numbers)
  8. deploy (second job)               -> GitHub Pages
```

The full history (backfill) ran once, locally; the data was checked and then pushed to the `data` branch. The air
quality archive needs no such push: each run first downloads the years it does not have, so a run that stops halfway is
completed by the next one.

## Ingest

Code: `src/mriaka/ingest/`. Settings: [`config.toml`](../config.toml).

- **One module per source** (`sources/<name>.py`, `NAME` = the config section = the partition `source=<name>`), with
  `fetch` (the request) and `to_frame` (an explicit Polars schema). The runner finds a module with `importlib` by
  its name, so a new source is one new file and one config section; the shared code does not change.
- **Config** has `[providers.<provider>]` for what the APIs of one provider share (User-Agent, timeout, retries,
  rate limits, attribution) and `[sources.<name>]` for one source (`provider`, `schedule`, `url`, optional
  `enabled = false`). `validate_config` checks it on load, so a broken `config.toml` fails at once with the source's
  name, not in the middle of a scheduled run. A provider of an enabled source without attribution is an error.
- **HTTP** (`http.py`): one `httpx` client per provider; retry on 429, 5xx and network errors; backoff 1, 2, 4 … s
  with "equal jitter", at most 60 s; the server's `Retry-After` wins (longer than 60 s = fail at once); 304 is a
  normal answer, not an error.
- **Open-Meteo shared code** (`open_meteo.py`, provider level): base parameters (city, `timezone=GMT`), the UTC check,
  column types, lineage columns, the pause per call.

### Storage: raw Parquet, one file per year

- Archives: `data/raw/source=<name>/year=YYYY/data.parquet`; forecasts: `data/raw/source=<name>/data.parquet` with
  **only the newest forecast** (no forecast history; it is needed only for an accuracy check, which is future work).
- **Every write is atomic:** a temporary file in the same folder, then `os.replace`. A failed run leaves the old file.
- **Raw data per source, unchanged:** the raw layer keeps the source's codes and bad values; dbt filters them.
  The mean is computed on top, so a new source or a new rule never needs a new download.

### Idempotency: three refresh patterns

A second run with the same range adds no rows. How each source picks up late data and corrections:

| Pattern | Sources | How |
|---|---|---|
| **Upsert window** (`storage.replace_window`) | Open-Meteo Archive, the air quality archive | The daily run downloads the last 30 days, reads the year file, replaces the rows in the window `[start, end)` by the key `(source, point/station, time)` and writes the whole year back. A plain overwrite would delete the rest of the year. In early January the window touches two years (on 10 January: 11 December – 10 January), so both files are rewritten. |
| **Whole years again** (`storage.refresh_years`) | NASA POWER (70 days), NOAA GHCNh (30 days) | A year is one cheap request or file, so the run downloads every year the window touches and overwrites those files: simpler than an upsert. ERA5 stays on the window, because a year of ERA5 costs ~29 Open-Meteo calls against 2.4 for 30 days. NASA needs 70 days because MERRA-2 replaces GEOS-IT about a month after the month ends. |
| **Whole series** | ЦГО, GHCN-Daily, GHCN-Monthly, ClimUAsd, SEAS5 | One page or one file has the whole series, so the monthly run reads everything again. |
| **Newest only** | Forecasts, current | Overwrite the single file. |

**MET Norway conditional requests.** The terms ask to respect `Expires` and to send `If-Modified-Since`. The state
(`last_modified`, `expires`) is stored as columns of MET Norway's own Parquet file, so it travels with the data on the
`data` branch, with no extra state file. Before `Expires` there is no request (a success); a 304 keeps the same rows
with a new `ingested_at` and `expires` (the forecast is confirmed as the newest, so freshness does not warn).

**Ensembles** store only mean / min / max over the members (control included) and the member count per day, model and
variable (`open_meteo.member_stats`). A column with only nulls (a model after its horizon) is cast to Float64
explicitly; the Null type broke the concat.

**Forecast shape.** The forecast is stored long: one row per (model, time). Hours after a model's horizon (all
variables null) are dropped. A model without data is a warning; only all models empty is an error.

### Schedule and catch-up

A source is **due** when its last success is older than its newest schedule slot: the moment of the run itself
(`every_run`), the start of the hour (hourly), `daily_hour_utc` = 06:00 UTC (daily), `monthly_day` = the 6th at that
hour (monthly; SEAS5 updates on the 5th).
The last successes are in `data/raw/_runs.json`, which travels on the `data` branch.

Why not "run the daily sources only at 06:xx": GitHub documents that runs "can be delayed during periods of high
loads … High load times include the start of every hour" and that "some queued jobs may be dropped". With a fixed
hour, one lost run would lose a day; with the slot rule, the next run does the missed work.

**Each page changes at the pace of its own data** (decision 2026-12-04). Every run builds every page (export and
build take ~2 s, and a Pages deploy replaces the whole site anyway), but only the "now" sources are downloaded on
every run:

| Page | Data | Downloaded | Why this pace |
|---|---|---|---|
| Now: the weather now | Open-Meteo current, MET Norway; the other models from the hourly forecast, interpolated to now | every run (20 min) | `current=` changes at :00, :15, :30, :45 |
| Now: the next hours and days | the forecast consensus | hourly (MET Norway: every run, gated by `Expires`) | a model gives a new run only every 3–12 h (below); with 7 models a new run arrives about every hour |
| Now: the air quality; History: the air by month and hour (its archive) | the CAMS model | hourly, daily | hourly values; the CAMS model has one new run a day |
| Months | EC46, Ensemble, SEAS5 | daily, monthly | EC46 updates daily, SEAS5 monthly |
| History | archives | daily, monthly | the archives come 3–6 days late |

Model update cycles (Open-Meteo `api.open-meteo.com/data/<dataset>/static/meta.json`, `update_interval_seconds`,
read 2026-12-04 21:47 UTC; "late" = availability − start of the newest run): ECMWF IFS (`ecmwf_ifs025`) 6 h, 7.5 h
late; AIFS 6 h, 6.4 h; GFS (`ncep_gfs025` / `ncep_gfs013`) 6 h, 8.1 / 7.4 h; ICON global 6 h, 4.8 h, ICON-EU 3 h,
3.4 h; GEM (`cmc_gem_gdps_15km`) 12 h, 6.8 h; JMA (`jma_gsm`) 6 h, 9.6 h; UKMO global 6 h, 9.0 h. Which dataset each
`*_seamless` model uses for Kyiv: not checked. A 20-minute forecast download would cost 12.65 calls a run (+~600 a
day) and would mostly return the same values.

On the Now page, "updated" is the newest download it shows (the current weather or the forecast), so it moves every
20 minutes; on Months it is the ensembles.

The "now" and hourly sources run first; one failure does not stop the others. `ingest run --dry-run` prints what is due and why;
`--now` sets the clock; `--only <name>` runs one source.

### Why a Cloudflare Worker starts the run

GitHub's `schedule` trigger created **no runs at all** (slots 14:17 and 15:17 on 2026-12-04;
`actions/runs?event=schedule` → `total_count` 0), although the workflow was active and the cron was on `main`.
The cause is on GitHub's side: in [community discussion 206019](https://github.com/orgs/community/discussions/206019),
since 2026-08-26 many repositories (also new, public, Free) get no cron runs or runs 2–11 hours late. What did not help
(2–4 people each): another cron minute, disable/enable the workflow, a push to the default branch. What helped (~5
people): an external scheduler that calls the `workflow_dispatch` API.

So a Cloudflare Worker ([`trigger/worker.js`](../trigger/worker.js), free plan, Cron Trigger `17,37,57 * * * *` UTC) sends
`POST /repos/vldtsw/mriaka/actions/workflows/pipeline.yml/dispatches` with `{"ref":"main"}`. It uses a fine-grained
token (only this repository, "Actions: Read and write"), stored as a Worker secret, not in the repo. 204 = run
created; any other answer throws (visible in the Worker logs). The `schedule` trigger was removed, because it never
fired. :17 and not :00: away from the busy start of the hour; :37 and :57 for the weather now (2026-12-04). How to renew the token: [operations.md](operations.md).

## The `data` branch

Each Actions run starts on a clean machine, so the raw files must live somewhere between runs.

**Decision (2026-12-04): the `data` branch of the same repository.** `scripts/push_data_branch.sh` builds a commit
**without a parent** directly from `data/raw` (a temporary index + `git write-tree` + `git commit-tree`, so the
working folder and `main` are never touched) and force-pushes only `data`. The git history does not grow. The branch
root is the contents of `data/raw`, so the workflow checks it out with `path: data/raw`. No account, no secrets.

The data is public, which the licences allow with attribution (Open-Meteo, MET Norway, NASA POWER: CC BY 4.0; NOAA:
public domain; ЦГО: with a link). Data with stricter terms (WeatherNext, raw SYNOP from Ogimet) could not go there;
it would need a private bucket (Cloudflare R2 or Hugging Face Storage Buckets were the candidates).

Rejected: Actions cache (an entry is deleted after 7 days without access), Actions artifacts (90 days at most),
commits to `main` or Release assets (the history grows with every overwrite), Backblaze B2 (sources disagree about
paid transactions), Tigris (10 000 class A requests a month: too close), MotherDuck Lite (blocks queries after the
limit).

Sizes after the backfill: `data/raw` 25 MB; the branch 288 files, 23.8 MB. Whether GitHub limits a force-push of a
branch every 20 minutes: not checked.

## GitHub Actions

**`pipeline.yml`**, two jobs:
- `build` (`contents: write`): note the start time (`RUN_STARTED_AT`) → check out `main` → check out `data` into `data/raw` (`fetch-depth: 1`) → `uv sync` →
  `ingest run` → `push_data_branch.sh` → `dbt source freshness` → `dbt build` → `dbt docs generate` → export →
  build → Tailwind → `build --measure` → upload the Pages artifact.
- `deploy` (`pages: write`, `id-token: write`): `deploy-pages`. Two jobs, so that only the deploy step has the Pages
  permission (least privilege, as in GitHub's own Pages examples). One job would be ~10 s faster (a code deploy:
  58 s = 38 s build + 10 s deploy + the wait for the second machine), but then the job that downloads the sources
  and installs the Python packages could also publish the site; two jobs kept (user, 2026-12-05).

**Two kinds of run** (2026-12-04), told apart by their `run-name` in `gh run list`:
- `pipeline` (`workflow_dispatch`): the Worker at :17, :37 and :57, or "Run workflow". It ingests the due sources, then builds and
  deploys. The input `ingest` (default on; the Worker sends no inputs) can switch the ingest off for a manual run.
- `deploy code (no ingest)` (`push` to `main`: `dev` after its green CI, or a merged Dependabot pull request; not for
  `docs/**` or `README.md`): it
  builds and deploys the new code from the raw data already in `data`, so a new page goes live at once, and
  "updated" on the pages moves only with new data (a code deploy that also ingested moved it, 2026-12-04).
- **Every data run pushes `data`**, also a run that downloaded only the weather now: a code deploy builds the site
  from `data`, so without the push it would show an older "now" than the page before it. 72 runs, pushes and deploys a
  day are allowed for Pages: "a *soft* limit of 10 builds per hour. This limit does not apply if you build and publish
  your site with a custom GitHub Actions workflow" (docs.github.com, "GitHub Pages limits"). A GitHub limit on
  frequent force-pushes: not checked. A full run takes ~66 s (21:17 UTC on 2026-12-04: dbt freshness 5 s, dbt
  build 5 s, deploy job ~14 s).

Rules:
- **`permissions: {}`** at the workflow level; each job asks for its own.
- **Actions pinned to a commit SHA** (the tag in a comment): a tag can move, a SHA cannot.
- **The token only for the push step:** `persist-credentials: false` in both checkouts; the push step gets the token
  as an HTTP header through `GIT_CONFIG_*` (as checkout itself does). `uv sync` and the other steps never see a
  token with write access.
- **`concurrency: pipeline`, `cancel-in-progress: false`, `queue: max`** for both kinds of run: a new run waits, so
  two runs never replace `data` together. Without `queue: max`, GitHub keeps one pending run per group and cancels
  an older pending one (GitHub docs: "`single` (default): At most one job or workflow run can be `pending` … `max`:
  Up to 100"); with three runs an hour plus code deploys, every run now waits its turn.
- **The `data` push runs also after a failed ingest** (`!cancelled()` and the ingest step ran), so the successful
  sources and their times in `_runs.json` are kept. **Never** when the ingest did not run (for example the `data`
  checkout failed): then `data/raw` is not the full history, and a push would erase the archive.
- `UV_LOCKED=1` (`uv.lock` must match `pyproject.toml`), `UV_NO_DEV=1` (no pytest/ruff in the pipeline);
  `ubuntu-24.04`, not `latest`.
- **Only `main` writes:** the `data` push and the deploy run only on `main`, and `main` is protected
  ([branches](#branches)), so the `contents: write` token of the `build` job can push only `data`.
- **dbt docs** run with `continue-on-error`: a failure there never stops the weather site.
- **Updates:** [`dependabot.yml`](../.github/dependabot.yml) opens one grouped pull request a week for the actions
  and one for `uv.lock`; CI checks it like any branch. The uv version, Tailwind and ECharts stay pinned by hand, each
  with a checksum.

**Red or green.** A run is red only when the site could not be updated: every "now" or hourly source that ran failed
(the exit code of `ingest run`, `runner.run_sources`), or a later step broke. Checked on a clean copy (2026-12-04):
Forecast broken (404) → exit 0 and a warning on the page; all of them broken → exit 1. A stale source shows on the page as "Open-Meteo Forecast: no new data
since 11:19": `dbt source freshness` writes `dbt/target/sources.json`, and `export_common.py` turns it into warnings.
The freshness limits live next to the source descriptions in dbt (`_sources.yml`), which is the idiomatic dbt tool for
it.

**What went wrong in a run** (`ingest/http.py`, `ingest/problems.py`, since 2026-12-28; before, two failed connections
cost two minutes and the log gave no reason):
- The log has one line per answer (status, seconds, size). A failed try says after how long, the error's text, and for
  a failed connection whether the name resolved and to which address. From the runner's side the log cannot say *why*
  a server does not answer, only which step failed: DNS, connection, answer, or an HTTP error with the server's reason.
- Three limits keep one dead provider from using up the job's 20 minutes, after which nothing is saved: 10 s for a
  connection, no new retry after 3 minutes in one request, no new source after 10 minutes in one run. A source that
  is left out stays due for the next run.
- Every retry, slow answer (over half of the provider's timeout) and failure is a warning or an error on the run's
  page, next to a table of the sources with their times. They stay in `data/raw/_problems.json` for 14 days, on the
  `data` branch: a source with problems in 3 runs within 24 hours gets the warning "frequent problems". One retry is
  normal, and no single log shows that it happens every hour.

**Audits** (2026-12-04): `zizmor` v1.33.1: no findings (the `pedantic` persona found 2 info items, jobs without
`name:`, fixed). `actionlint` 1.7.12 + shellcheck 0.11.0: 0 findings. A control copy with an error in `steps.*` and
`$undefined_var` in `run:` gave 2 findings, so shellcheck really checks the `run:` scripts.

### CI

[`ci.yml`](../.github/workflows/ci.yml) runs on every pull request and on every push to any branch except `data`
(`branches: ["**", "!data"]`), with `contents: read` and the same pinned actions. Steps: ruff, ruff format, mypy,
pytest, sqlfluff, `dbt build` + `dbt docs generate` on a sample, export with a fixed clock (`--now 2026-12-04T09:17`),
build, Tailwind, `build --measure`, and the phone check (`scripts/screens.py --sizes main`, Playwright's own Chromium, restored from
`actions/cache` with the Playwright version as the key: its download was 23 s of a 72 s job on 2026-12-06; the page clock
fixed by day and at night): the one-screen pages must fit the Pixel 7a, and no page may pass the right edge or log
an error ([frontend.md](frontend.md#quality-checks)). Added 2026-12-05, after a design change made Now scroll on the
Pixel 7a and nobody had run the check by hand. Why every branch: `dev` is checked before it goes to `main` (the ruleset needs that green job on the
same commit); CI only on `main` would be too late, because the scheduled runs use `main`.

**CI runs dbt on a sample, not on the `data` branch:** `tests/fixtures/dbt_raw/` (595 KB of real files from
2025–2026, made by `scripts/make_dbt_sample.py`). So the result depends only on the commit, and a source outage never
turns CI red. The models do not use `now()`, so the build is deterministic. GHCN-Daily in the sample
starts in 2000: the contract of `mart_on_this_day` (not null) needs a station record for all 366 days, and 2005+ gives
rain on 365 days (2010+ only on 240). The normal uses `--vars '{normal_first_year: 2025, normal_last_year: 2025}'`.
A new raw column needs only that source's file again: on 2026-12-05 the forecast file was replaced by a fresh one
(with `precipitation_probability`); the other files stay the snapshot of 2026-12-04.

**The pre-commit hook runs the CI checks before the commit** (2026-12-07). The user's rule: a slow commit is better
than a red CI. Until then the hook had only the two checks below, and a push went red on mypy (three type errors in
`build.py`), which needed a second commit. Now `scripts/pre-commit` copies the index (what the commit holds, not the
working tree that several sessions share) to `.git/mriaka-ci/tree` and runs there the steps of `ci.yml`: `ruff
check`, `ruff format --check`, `mypy` and `pytest` on every commit that changes more than `docs/` and `*.md`;
`uv lock --check` (CI's `UV_LOCKED`) when it changes `pyproject.toml` or `uv.lock`; `sqlfluff lint` and `dbt build`
on the sample when it changes `dbt/`, the sample, `.sqlfluff`, `pyproject.toml` or `uv.lock`; and, when it changes
an input of the site (`src/mriaka/` except the ingest, `dbt/`, the sample, `config.toml`, `screens.py`,
`tailwind.sh`), the rest of CI: export with CI's clock, build, Tailwind, `build --measure` and the phone check.
**The same data and clock as CI** (2026-12-14): until then the phone check ran on the working tree and the local
`site/data` (files of different days), so a commit that made Now 3 px too high for the iPhone 16 app on the sample
passed the hook and CI went red on the next push (`scripts/pre-commit --rev 5676459` stops it now). Fast because:
the sample's database is cached in `.git/mriaka-ci/sample/` per staged `dbt/` + sample + `uv.lock`, so only a commit
that changes them builds it; sqlfluff runs while dbt builds and pytest while the site is checked; the copy links the
repository's `.cache/` (the pinned Tailwind binary; without it every commit downloaded it, 8.6 s); mypy keeps its
cache in `.git/mriaka-ci/` (0.2 s, 3.5 s without). Measured 2026-12-14: Python only 4.6 s, with the site 6.3 s, with
`dbt/` (or the first commit after a `dbt/` change of another session) 12.5–13.6 s.
A version commit (only the `version =` lines of `pyproject.toml` and `uv.lock`) runs only `uv lock --check` (2026-12-07):
its tree is the last commit's, which passed the hook, plus a new number; before, it ran every check and dbt (25.5 s,
now 0.1 s, measured in a throwaway clone).
`scripts/pre-commit --rev <commit> [--base <commit>]` runs the same checks on a commit that exists already, as if the
changes since `base` (default: its parent) were one commit: before a push, on the combined commits of several
sessions, each of which passed the hook alone.
Tested on a temporary index: a staged type error, a format error, a failing test and a SQL style error each stopped
the commit (2026-12-07); a dependency added to `pyproject.toml` without `uv.lock` too (2026-12-14). The checks run without the `GIT_*` variables that git gives a hook, because `test_push_data_branch.py`
runs git in its own temporary repository and would otherwise read the commit's index. CI keeps every step: it is the
gate of `main`, and it checks what no local hook sees (Dependabot pull requests, a commit made with `--no-verify`).

**The sample cannot see the live data, so a pre-commit hook checks the schema against it** (2026-12-05). The pull
request that started reading `precipitation_probability` was green in CI (its sample had the column) and the merge's
code deploy failed in `dbt build`: the stored forecast in the `data` branch was older than the new ingest and had no
such column; the site kept its last version until the next forecast ingest. `scripts/pre-commit` therefore creates
the staging views (`dbt run --select staging`) on a copy of the `data` branch whenever a commit changes
`dbt/models/staging/`, `dbt/macros/`, `config.toml` or `src/mriaka/ingest/` (about 7 s; the copy is cached in
`.git/mriaka-data/` per commit of `data`; its own database, so the local one is not touched; skipped with a warning
when offline). It builds the staged `dbt/` folder, not the working tree (2026-12-06): several sessions share the
working tree, and an unstaged model of another session that read a column not yet in `data` blocked an unrelated
commit. The user chose the hook over a CI step, to see the error at the commit. Measured on that day: it fails
with the same `Binder Error` as the deploy.

**A new raw column takes two steps:** (1) a commit that only stores it (the ingest and `config.toml`; staging does
not read it yet), merged; (2) after a run on `main` has stored the source again in `data` (the forecast every hour at
:17), a commit that reads it in staging. The hook refuses step 2 until the column is in `data`.

## Tests

The pytest and dbt tests, and the rule for what gets a test: [data-model.md](data-model.md#tests).

## Branches

- `main` is the live code; the scheduled runs always use it. The ruleset "protect main" takes a commit only when it
  already has a green CI job "Lint, tests, dbt on the sample", and allows no deletion, no force push and no bypass,
  not even for the admin. So `dev` is pushed, its CI runs, and then the same commit goes to `main` by a fast-forward
  push of that exact commit (`git push origin <sha>:main`, not `dev:main`: several sessions commit to `dev`, so
  `dev` can move on while CI runs). From 2026-12-04 to 2026-12-05 the ruleset also needed a pull request (merge
  commits only); it was removed, because with one developer and no reviews a pull request only added a merge commit
  to the history, and the CI gate does not need it. GitHub: "any commits must either be pushed to another branch and
  then merged or pushed directly to the protected branch" (docs.github.com, "About protected branches"). Tested on
  2026-12-05: a direct push of a commit without CI was refused (`GH013 … Required status check "Lint, tests, dbt on
  the sample" is expected`), and the push of `dev` after its green CI was accepted. Dependabot still opens pull
  requests; one is merged after its CI, and then `dev` fast-forwards to `main` before the next push.
- `dev` is the one work branch for every task, never force-pushed; `main` and `dev` have the same history. A manual
  "Run workflow" on `dev` tests the whole pipeline on a clean machine without writing `data` or deploying.
- `data` holds the raw data and is written only by runs on `main`.
- **Version** (2026-12-05): written only in `pyproject.toml` (and `uv.lock`, which `uv version --bump minor|patch`
  changes with it); the HTTP User-Agent reads its major.minor from the installed package, and `dbt_project.yml` has
  no `version` (optional in dbt 1.12). It is raised once per release to `main`, in its own commit "Version 0.x.y"
  on `dev` before the push: minor for a new page, source or visible feature, else patch; a push of only docs
  raises nothing. Before, every commit raised it in five files, and two sessions on `dev` at the same time
  conflicted in all five (2026-12-05: in four minutes, two commits raised it, to 0.12.0 and 0.12.1, and two fixes
  did not).

## Stack

| Area | Choice | Why |
|---|---|---|
| Ingest | Python 3.12, `uv`, `httpx`, Polars (explicit schemas), Parquet | Retry/backoff and conditional requests are simple in `httpx`; explicit schemas catch API changes. DuckDB `.pl()` needs `pyarrow`, which the project does not have, so code uses `fetchall()` + a Polars schema. |
| Transform | DuckDB + dbt-core + dbt-duckdb | Tests, contracts, freshness and docs in one tool; DuckDB reads Parquet in place. |
| Quality | `pytest` + `respx`, `ruff`, `mypy`, `sqlfluff`, dbt tests | mypy (default mode, `src` and `tests`) checks the type hints; Polars dtypes are written as instances (`pl.Float64()`), which its type stubs expect in a schema. |
| Site | Jinja2, Tailwind v4 standalone CLI, ECharts 6 custom build | No npm, no front-end framework: all logic stays in Python. See [frontend.md](frontend.md). |
| Platform | GitHub Actions, GitHub Pages, a Cloudflare Worker | 0 € a month. |
