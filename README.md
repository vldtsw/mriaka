# Mriaka

[![ci](https://github.com/vldtsw/mriaka/actions/workflows/ci.yml/badge.svg)](https://github.com/vldtsw/mriaka/actions/workflows/ci.yml)
[![pipeline](https://github.com/vldtsw/mriaka/actions/workflows/pipeline.yml/badge.svg)](https://github.com/vldtsw/mriaka/actions/workflows/pipeline.yml)

*A puddle-sized data lake for Kyiv weather.* (*мряка*, "mriaka", is Ukrainian for drizzle.)

A fast, mobile-first weather site for **Kyiv** that combines 11 free weather sources into one consensus
forecast, with a long climate archive (back to 1881). There is no server: a scheduled data pipeline
(Python + DuckDB + dbt) precomputes everything, and GitHub Pages serves static files at no cost.

- **Live site:** https://vldtsw.github.io/mriaka/ (the weather now every 20 minutes, the forecast every hour)
- **How it works:** https://vldtsw.github.io/mriaka/how-it-works.html (the pipeline on one page)
- **dbt docs:** https://vldtsw.github.io/mriaka/docs/ (every model, column and test, and the lineage graph)

> **Status: work in progress, close to the first full version.** Every source and every page below is live.

## What the site shows

<p>
  <img src="docs/screenshots/now.webp" width="200" alt="Now: the current temperature, the next hours, sunrise and sunset, tomorrow, wind and humidity">
  <img src="docs/screenshots/7-days.webp" width="200" alt="7 days: a chart of the daily max and min with the spread of the models, then one row per day">
  <img src="docs/screenshots/months.webp" width="200" alt="Months: the 45-day outlook of three ensemble models against the normal, then week by week">
  <img src="docs/screenshots/history.webp" width="200" alt="History: the normal and the records of this day since 1881, and how far recent days were from the normal">
</p>

*Phone screenshots of the four main pages, 4 December 2026.*

| Page | Content |
|---|---|
| **Now** | The weather now (temperature, "feels like", wind, humidity, pressure and its trend), the next 6 hours, the sun, tomorrow |
| **7 days** | One screen: a chart of min / max with the spread of the models, then one line per day (min / max, rain, wind); a tap opens the models' range, "rain in N of M models" and the hours |
| **Months** | A 45-day outlook (ECMWF EC46 + GEFS / GEM ensembles), week by week against the normal, a 6-month outlook (SEAS5) |
| **History** | "On this day" (the station's records since 1881 as a scale, with the normal and today's forecast on it, and today's place among all the years), how far each recent day was from the normal, the observatory's last 12 months, warming stripes since 1881 |
| **Sources** | Every source, its credit and its licence |
| **How it works** | The pipeline, the sources and how often each is downloaded, the rules of the mean |

The site works as an app on a phone (PWA): it can be added to the home screen, and offline it shows the pages
from the last visit. A saved page that no run can have replaced yet opens at once, without a wait for the
network (the service worker compares its `Last-Modified` with the run schedule).

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        OM[Open-Meteo<br/>Archive, Forecast,<br/>Ensemble, Seasonal]
        MET[MET Norway]
        NASA[NASA POWER]
        NOAA[NOAA GHCNh /<br/>GHCN-Daily]
        CGO[ЦГО Kyiv<br/>observatory]
    end

    subgraph GHA["GitHub Actions (one workflow, every 20 min)"]
        ING[ingest<br/>Python, httpx, Polars]
        DBT[dbt-duckdb<br/>staging → normalized →<br/>consensus → marts]
        BUILD[export + build<br/>JSON, Jinja2, ECharts,<br/>dbt docs]
    end

    RAW[(data branch<br/>raw Parquet)]
    PAGES[GitHub Pages]
    CRON[Cloudflare Worker<br/>cron :17, :37, :57]

    CRON -. workflow_dispatch .-> GHA
    Sources --> ING --> RAW --> DBT --> BUILD --> PAGES
```

One workflow runs every 20 minutes, at :17, :37 and :57 (:17 is away from the busy :00). A Cloudflare Worker with a Cron Trigger
([`trigger/worker.js`](trigger/worker.js)) starts it through the GitHub API (`workflow_dispatch`), because GitHub's
own `schedule` trigger can start hours late or not at all
([community discussion](https://github.com/orgs/community/discussions/206019)), so the workflow does not use it.
A merge into `main` also starts it, but then it only builds and deploys the new code from the stored raw data: data
is downloaded only by the runs of the Worker. Each of these runs:

1. It checks out the `data` branch, which holds the raw Parquet files from earlier runs.
2. It downloads only the sources that are due: the weather now on every run (every 20 minutes), forecasts
   every hour, archives once a day, and climate tables once a month.
3. It replaces the `data` branch with one new commit, so the git history does not grow.
4. `dbt source freshness` marks every source whose newest data is older than its schedule allows.
5. dbt builds every table from zero from the raw files and runs the tests. A failed test stops the run, so bad
   data never gets to the site.
6. `dbt docs generate --static` writes the dbt docs as one page (`/docs/`).
7. Export and build scripts write small JSON files and render the HTML pages; a second job deploys them to
   GitHub Pages.

The workflow is [`.github/workflows/pipeline.yml`](.github/workflows/pipeline.yml). The run is red only when the
site could not be updated: every "now" and hourly source that ran failed, or a later step broke.

### CI

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every pull request and every push to a branch except `data`:
`ruff`, `pytest`, `sqlfluff`, and the whole dbt project (build, tests, docs) on a small sample of real raw data
(`tests/fixtures/dbt_raw/`, 2025–2026, 0.6 MB). The sample, not the live `data` branch: the result depends only on
the commit, so a source outage never turns a pull request red. Then it exports and builds the pages with a fixed
clock.

### Branches

- `main` — the live code. The runs always use it. It changes only through a pull request with a green CI
  (a ruleset, no bypass), so a merge into `main` is the one way to change the live pipeline.
- `dev` — the one work branch, for every task. A pull request `dev` → `main` is merged with a merge commit, so `dev`
  never needs a force push. A manual run on `dev` ("Run workflow") tests the whole pipeline on a clean machine, but it
  does not replace the `data` branch and does not deploy the site.
- `data` — the raw data, written only by runs on `main` (one commit, replaced on every run).

### Design decisions

Each decision has its reason and evidence in [`docs/`](#docs).

- **No server.** One city means that all data and analytics can be computed in advance; the site is static
  files only.
- **Raw data per source.** Each source is stored separately (`source=<name>/…`), and the consensus is computed
  on top. A new source is one new module; the shared code does not change.
- **Idempotent ingest.** A second run with the same range adds no rows; every write is atomic. Late data and
  corrections come in through three refresh patterns: an upsert window, whole years again, or the whole series
  ([architecture](docs/architecture.md#idempotency-three-refresh-patterns)).
- **Missed runs catch up.** A source runs when its last success is older than its last planned time, so the next
  run does the work of a missed one.
- **dbt builds from zero** in about 3 seconds (107 nodes); incremental models only if a build takes over 5 minutes.
- **One failed source does not stop the site.** The others update it, and `dbt source freshness` puts a warning on
  Now ("Open-Meteo Forecast: no new data since 11:19").
- **Python computes, the browser draws.** The chart settings are built in Python and embedded in the page; a custom
  ECharts build loads only when a chart comes near the screen ([front end](docs/frontend.md#charts)).

## How the average is calculated

- **Equal weights.** Every independent source has the same weight. The page shows the min–max range next
  to the average.
- **One model = one vote.** Models that are really the same model count once: the whole ERA5 family is one
  vote, and station 33345 is one vote, even though it appears in three datasets.
- **Values that cannot be averaged directly:**
  - weather icon: the most common weather code across the models;
  - wind direction: the circular mean (the mean of 350° and 10° is 0°, not 180°);
  - rain: the mean in mm, plus "rain in N of M models".
- **Days are Kyiv days** (00:00–24:00 `Europe/Kyiv`); raw data is stored in UTC. A Kyiv day has 23, 24 or
  25 hours (daylight saving time), and dbt unit tests cover both changes.
- **Daily values per model first, then the average.** Each model's min, max and rain come from its own
  hours; a model counts for a day only when it has every hour of that day. So a model that ends earlier
  (its forecast horizon) never pulls the average of a day it only half covers.
- **Rain belongs to the hour before its time stamp.** The hourly rain value at 00:00 is the rain from 23:00
  to 24:00, so it counts for the day before.
- **History** uses the sources that existed on each day: the station from 1881, plus ERA5 from 1940, plus
  NASA POWER from 1981 (rain and wind only). Charts show the number of sources.
- **NASA POWER votes for rain and wind, not for temperature.** In 1991–2020 its January nights are about 4 °C
  colder than the Kyiv station's (mean minimum −9.3 vs −5.4 °C), while July is close. Such a seasonal error does
  not cancel in a mean: with NASA, the January normal was −4.3 °C against the official −3.2 °C. Without it, every
  month of the normal is within 0.5 °C of the official one (a dbt test checks 0.75 °C).
- **Normal** = the 1991–2020 mean (the WMO standard period) over a ±7-day window; **anomaly** = actual − normal
  for the same day of the year.

## Docs

| Document | What is in it |
|---|---|
| [Architecture](docs/architecture.md) | The pipeline, storage on the `data` branch, idempotent refresh patterns, scheduling and catch-up, GitHub Actions security, CI |
| [Data model](docs/data-model.md) | The dbt layers, time zones and Kyiv days, the rules of the mean, the station and NASA POWER decisions with evidence, normals, data quality, tests |
| [Data sources](docs/sources.md) | Every evaluated source with evidence: limits, licences, costs, quirks, known gaps; sources not used and why |
| [Front end](docs/frontend.md) | Pages, design, charts, the PWA and its fast start, measurements |
| [Operations](docs/operations.md) | Health checks, the Cloudflare Worker token, regular tasks, risks |

## Tech stack

- **Data:** Python 3.12, `uv`, `httpx` (retry and backoff), Polars (explicit schemas), Parquet, DuckDB,
  dbt-core + dbt-duckdb (data tests, unit tests, contracts, source freshness, docs), `pytest` + `respx`
  (mocked HTTP), `ruff`, `sqlfluff`.
- **Site:** Jinja2 (static multi-page site), Tailwind CSS v4 (standalone CLI, no npm), Apache ECharts 6 (custom
  build), a service worker for the PWA.
- **Platform:** GitHub Actions (the pipeline and CI), GitHub Pages (hosting), a Cloudflare Worker (the start
  every 20 minutes).

## Run locally

Run every command from the project root (the code reads `config.toml`).

```bash
uv sync                                    # install the environment
uv run pytest                              # tests (HTTP is mocked with respx; fixtures are real API answers)
uv run ruff check && uv run ruff format --check   # lint and format the Python code
uv run sqlfluff lint dbt/models dbt/tests  # lint the SQL

# The hourly run (GitHub Actions runs it every hour): every source that is due now.
uv run python -m mriaka.ingest run --dry-run   # only show which sources are due, and why
uv run python -m mriaka.ingest run             # download them into data/raw/
uv run python -m mriaka.ingest run --only open_meteo_forecast   # one source, due or not

# Archives: the full history once (one request or file per year); the daily run then refreshes the recent days.
uv run python -m mriaka.ingest backfill open_meteo_archive --from-year 1940 --to-year 2026
uv run python -m mriaka.ingest backfill noaa_ghcnh
uv run python -m mriaka.ingest backfill nasa_power

# Look at a raw file with DuckDB.
uv run python -c "import duckdb; duckdb.sql(\"from 'data/raw/source=open_meteo_current/data.parquet'\").show()"

# dbt: build every model from the raw files into data/mriaka.duckdb and run the tests (a few seconds).
export DBT_PROJECT_DIR=dbt DBT_PROFILES_DIR=dbt
uv run dbt source freshness                # stale sources -> dbt/target/sources.json -> warnings on the page
uv run dbt build
uv run dbt docs generate --static          # the docs as one page: dbt/target/static_index.html

# The site: the marts -> site/data/*.json -> site/*.html + CSS, then a local preview at http://localhost:8000
uv run python -m mriaka.export
uv run python -m mriaka.build
scripts/tailwind.sh                        # downloads the pinned Tailwind CLI once (checksum-verified)
uv run python -m http.server -d site
uv run scripts/screens.py                  # every page on 10 phones: a text report (fits, overflow, errors) + screenshots
```

Without the full history, run dbt on the CI sample: copy `tests/fixtures/dbt_raw` to `data/raw` and add
`--vars '{normal_first_year: 2025, normal_last_year: 2025}'` to `dbt build`. Remake the sample with
`uv run python scripts/make_dbt_sample.py` when the schema of a raw source changes.

All settings (city, storage path, source settings and limits, credits) are in [`config.toml`](config.toml). No
source needs an API key.

## Project layout

```
config.toml                          # city, storage, one section per provider and per source
.github/workflows/pipeline.yml       # the hourly run: ingest -> data branch -> dbt -> site -> GitHub Pages
.github/workflows/ci.yml             # every PR and push: ruff, pytest, sqlfluff, dbt on the sample
trigger/worker.js                    # Cloudflare Worker: starts the hourly run via the GitHub API
scripts/
  push_data_branch.sh                # replace the `data` branch with one commit of data/raw
  tailwind.sh                        # the pinned Tailwind CLI -> site/static/app.css
  build_echarts.sh, echarts_entry.js # the custom ECharts build (static/vendor/)
  render_icons.sh                    # the PWA icons from icon.svg
  make_dbt_sample.py                 # the raw-data sample for CI
  screens.py                         # check the built pages on 10 phones (Playwright, Chromium)
src/mriaka/
  config.py                          # load_config(), validate_config()
  ingest/
    __main__.py                      # CLI: python -m mriaka.ingest run | backfill <name>
    runner.py                        # which sources are due, catch-up, one failure does not stop the others
    http.py                          # shared httpx client with retry/backoff
    storage.py                       # atomic, idempotent Parquet writes; window replace by key
    open_meteo.py                    # what the Open-Meteo sources share: params, types, UTC check
    sources/<name>.py                # one module per source (11): fetch + to_frame + run
  export.py                          # marts (DuckDB) -> site/data/*.json: Now and 7 days; runs every page export
  export_common.py                   # what the exports share: reading marts, dbt vars, freshness warnings, JSON
  export_months.py, export_history.py   # the Months and History data
  export_cgo.py                      # History: the official ЦГО monthly series
  charts.py                          # ECharts options as Python dicts -> site/data/charts/*.json -> the pages
  sun.py, weather_codes.py           # sun and moon (astral); WMO codes -> labels and icons
  build.py                           # site/data/*.json -> site/*.html (Jinja2), the service worker
  templates/                         # one template per page + the shared frame, footer and macros
  static/                            # fonts, icons, scripts (charts, Now, PWA), the ECharts build
  styles/design.css                  # the design system: colours, cards, colour blocks (one file)
  styles/app.css                     # Tailwind input: imports design.css, the font
dbt/
  models/staging/                    # one view per raw source: clear names with units
  models/normalized/                 # common units, Kyiv time and day, daily values per model and per station
  models/consensus/                  # the equal mean with its low / high, for forecasts and observations
  models/marts/                      # what the pages read (enforced contracts)
  models/overview.md                 # the front page of the dbt docs
  tests/                             # singular data tests (no missing days, sane values, ...)
tests/                               # pytest; fixtures/ holds real API answers and the dbt sample (dbt_raw/)
data/raw/                            # not in main (raw data goes to the `data` branch)
  source=<name>/year=YYYY/data.parquet   # archives
  source=<name>/data.parquet         # forecasts: only the newest one
  _runs.json                         # last success of each source
docs/                                # architecture, data model, sources, front end, operations
  screenshots/                       # the phone screenshots in this README
```

## Data sources and attribution

| Source | Used for | Licence / terms |
|---|---|---|
| [Open-Meteo](https://open-meteo.com/) — Archive (ERA5), Forecast, Ensemble, Seasonal | History, current weather, forecasts | [CC BY 4.0](https://open-meteo.com/en/licence); free API for non-commercial use |
| [MET Norway](https://api.met.no/) | Current weather and forecast | CC BY 4.0 ([terms of service](https://api.met.no/doc/TermsOfService)) |
| [NASA POWER](https://power.larc.nasa.gov/) | History: rain and wind (from 1981) | Cited as described at [power.larc.nasa.gov/docs/referencing](https://power.larc.nasa.gov/docs/referencing/) |
| [NOAA NCEI](https://www.ncei.noaa.gov/) — GHCNh, GHCN-Daily (station 33345) | Measured history (from 1881) | Public domain |
| [ЦГО ім. Б. Срезневського](https://cgo-sreznevskyi.kyiv.ua/) (Kyiv Central Geophysical Observatory) | Monthly data and the official 1991–2020 normals | Use allowed with a link to the source |

The footer of every page links every source; the [Sources page](https://vldtsw.github.io/mriaka/sources.html) has
the full credits and licences.

## Licence

The code is not open source: all rights reserved (see [LICENSE](LICENSE)). You may read it on GitHub, but you may not
copy it or use it, commercially or otherwise, without written permission. The ECharts build in
`src/mriaka/static/vendor/` keeps its own licences. The data keeps the licence of its source (see the table above).
