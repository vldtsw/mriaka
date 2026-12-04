# Mriaka

*A puddle-sized data lake for Kyiv weather.* (*мряка*, "mriaka", is Ukrainian for drizzle.)

A fast, mobile-first weather site for **Kyiv** that combines many free weather sources into one consensus
forecast, with a long climate archive (back to 1881). There is no server: a scheduled data pipeline
(Python + DuckDB + dbt) precomputes everything, and GitHub Pages serves static files at no cost.

> **Status: work in progress.** Live site: **https://vldtsw.github.io/mriaka/** (today + 7 days, updated every
> hour). The pipeline runs end to end in GitHub Actions: ingest for Open-Meteo Archive (ERA5, hourly from 1940),
> Forecast (7 models) and current weather; dbt models from the raw Parquet files to one daily table; and a first
> page. The other sources and pages come next.

## What the site will show

| Page | Content |
|---|---|
| **Now** | Current weather: temperature, "feels like", wind, humidity, pressure, update time |
| **7 days** | Daily min / max, rain and icon; hourly detail on tap; the average of all models with its min–max range |
| **Months** | A 45-day outlook (ECMWF EC46 + GEFS / GEM ensembles) and a 6-month anomaly outlook (SEAS5) |
| **History** | "On this day" across all years and anomalies against the 1991–2020 normal |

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

    subgraph GHA["GitHub Actions (one workflow, hourly)"]
        ING[ingest<br/>Python, httpx, Polars]
        DBT[dbt-duckdb<br/>staging → normalized →<br/>consensus → marts]
        BUILD[build<br/>Jinja2 + ECharts JSON]
    end

    RAW[(data branch<br/>raw Parquet)]
    PAGES[GitHub Pages]

    Sources --> ING --> RAW --> DBT --> BUILD --> PAGES
```

One workflow runs every hour at :17, away from the busy :00. A Cloudflare Worker with a Cron Trigger
([`trigger/worker.js`](trigger/worker.js)) starts it through the GitHub API (`workflow_dispatch`), because GitHub's
own `schedule` trigger can start hours late or not at all
([community discussion](https://github.com/orgs/community/discussions/206019)); the `schedule` trigger stays in the
workflow as a backup. Each run:

1. It checks out the `data` branch, which holds the raw Parquet files from earlier runs.
2. It downloads only the sources that are due: forecasts every hour, archives once a day, and climate
   tables once a month.
3. It replaces the `data` branch with one new commit, so the git history does not grow.
4. `dbt source freshness` marks every source whose newest data is older than its schedule allows.
5. dbt builds every table from zero from the raw files and runs the data tests.
6. Export and build scripts write small JSON files and render the HTML pages; a second job deploys them to
   GitHub Pages.

The workflow is [`.github/workflows/pipeline.yml`](.github/workflows/pipeline.yml). The run is red only when the
site could not be updated: every hourly source failed, or a later step broke.

Branches:

- `main` — the live code. The hourly runs always use it; a merge into `main` changes the live pipeline.
- `dev` — work in progress. A manual run on `dev` ("Run workflow") tests the whole pipeline on a clean machine, but
  it does not replace the `data` branch and does not deploy the site.
- `data` — the raw data, written only by runs on `main` (one commit, replaced on every run).

### Design decisions

- **No server.** One city means that all data and analytics can be computed in advance; the site is static
  files only.
- **Raw data per source.** Each source is stored separately (`source=<name>/…`), and the consensus is computed
  on top. A new source is one new module; the shared code does not change.
- **Idempotent ingest.** A second run with the same range adds no rows. Each write goes to a temporary file
  first and is then renamed, so a failed run never leaves a broken file. The daily archive run downloads the
  last 30 days again and replaces those rows by key, to pick up late data and corrections from the source.
- **Missed runs catch up.** A source runs when its last success is older than its last planned time (the
  start of the hour, 06:00 UTC each day, the 6th of each month). GitHub can delay or drop a scheduled run;
  the next run then does the missed work. The last success of each source is kept next to the raw data.
- **dbt builds from zero.** Every Actions run starts on a clean machine. With this data size, a full build is
  simpler and safer than keeping a database between runs. The rule: switch to incremental models only if a
  measured build takes longer than 5 minutes.
- **One failed source does not stop the site.** The site updates with the other sources and shows a warning
  for the stale one ("Open-Meteo Forecast: no new data since 11:19"). The warning comes from
  `dbt source freshness`: each source has a limit that follows its schedule (1 hour for hourly sources, 24 hours
  for daily ones), and a source over its limit is a warning, never an error.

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
  NASA POWER from 1981. Charts show the number of sources.
- **Normal** = the 1991–2020 mean (the WMO standard period); **anomaly** = actual − normal for the same day
  of the year.

## Tech stack

- **Data:** Python 3.12, `uv`, `httpx` (retry and backoff), Polars (explicit schemas), Parquet, DuckDB,
  dbt-core + dbt-duckdb (data tests, unit tests, contracts, source freshness), `pytest` + `respx`
  (mocked HTTP), `ruff`, `sqlfluff`.
- **Site:** Jinja2 (static multi-page site), Tailwind CSS v4 (standalone CLI, no npm), Apache ECharts 6.
- **Platform:** GitHub Actions (schedule and CI), GitHub Pages (hosting).

## Run locally

Run every command from the project root (the code reads `config.toml`).

```bash
uv sync                                    # install the environment
uv run pytest                              # tests (HTTP is mocked with respx; fixtures are real API answers)
uv run ruff check && uv run ruff format --check   # lint and format

# The scheduled run (GitHub Actions calls it every hour): every source that is due now.
uv run python -m mriaka.ingest run --dry-run   # only show which sources are due, and why
uv run python -m mriaka.ingest run             # download them into data/raw/
uv run python -m mriaka.ingest run --only open_meteo_forecast   # one source, due or not

# Archives: the full history once (one request or file per year); the daily run then refreshes the last 30 days.
uv run python -m mriaka.ingest backfill open_meteo_archive --from-year 1940 --to-year 2026
uv run python -m mriaka.ingest run --only open_meteo_archive   # the 30-day refresh, now

# Look at a raw file with DuckDB.
uv run python -c "import duckdb; duckdb.sql(\"from 'data/raw/source=open_meteo_current/data.parquet'\").show()"

# dbt: build every model from the raw files into data/mriaka.duckdb and run the tests (a few seconds).
export DBT_PROJECT_DIR=dbt DBT_PROFILES_DIR=dbt
uv run dbt source freshness                # stale sources -> dbt/target/sources.json -> warnings on the page
uv run dbt build

# The site: the marts -> site/data/*.json -> site/*.html, then a local preview at http://localhost:8000
uv run python -m mriaka.export
uv run python -m mriaka.build
uv run python -m http.server -d site
```

All settings (city, storage path, source settings and limits) are in [`config.toml`](config.toml). No source
needs an API key.

## Project layout

```
config.toml                          # city, storage, one section per provider and per source
.github/workflows/pipeline.yml       # the hourly run: ingest -> data branch -> dbt -> site -> GitHub Pages
scripts/push_data_branch.sh          # replace the `data` branch with one commit of data/raw
trigger/worker.js                    # Cloudflare Worker: starts the hourly run via the GitHub API
src/mriaka/
  config.py                          # load_config()
  export.py                          # marts (DuckDB) + source freshness -> site/data/daily.json
  build.py                           # site/data/*.json -> site/*.html (Jinja2)
  templates/index.html.j2            # the page
  ingest/
    __main__.py                      # CLI: python -m mriaka.ingest run | backfill <name>
    runner.py                        # which sources are due, catch-up, one failure does not stop the others
    http.py                          # shared httpx client with retry/backoff
    storage.py                       # atomic, idempotent Parquet writes; 30-day window replace
    open_meteo.py                    # what the Open-Meteo sources share: params, types, UTC check
    sources/<name>.py                # one module per source: fetch + to_frame + run
      open_meteo_archive.py          #   ERA5, hourly, one file per year
      open_meteo_forecast.py         #   7 models, one row per (model, hour)
      open_meteo_current.py          #   current weather, one row
dbt/
  models/staging/                    # one view per raw source: clear names with units
  models/normalized/                 # Kyiv time and day; daily values per model (23/24/25-hour days)
  models/marts/mart_daily.sql        # one row per Kyiv day: ERA5, then the forecast average
  tests/                             # singular data tests (no missing days, min <= max, ...)
tests/                               # pytest; fixtures/ holds real API answers
data/raw/                            # not in main (raw data goes to the `data` branch)
  source=<name>/year=YYYY/data.parquet   # archives
  source=<name>/data.parquet         # forecasts: only the newest one
  _runs.json                         # last success of each source
SOURCES.md                           # every evaluated data source, with evidence (in Ukrainian)
```

Planned: `.github/workflows/ci.yml` (tests on every pull request), `static/` (CSS and charts).

## Data sources and attribution

| Source | Used for | Licence / terms |
|---|---|---|
| [Open-Meteo](https://open-meteo.com/) — Archive (ERA5), Forecast, Ensemble, Seasonal | History, current weather, forecasts | [CC BY 4.0](https://open-meteo.com/en/licence); free API for non-commercial use |
| [MET Norway](https://api.met.no/) | Current weather and forecast | CC BY 4.0 ([terms of service](https://api.met.no/doc/TermsOfService)) |
| [NASA POWER](https://power.larc.nasa.gov/) | History (from 1981) | Cited as described at [power.larc.nasa.gov/docs/referencing](https://power.larc.nasa.gov/docs/referencing/) |
| [NOAA NCEI](https://www.ncei.noaa.gov/) — GHCNh, GHCN-Daily (station 33345) | Measured history (from 1881) | Public domain |
| [ЦГО ім. Б. Срезневського](https://cgo-sreznevskyi.kyiv.ua/) (Kyiv Central Geophysical Observatory) | Monthly data and the official 1991–2020 normals | Use allowed with a link to the source |

The site will show a link to Open-Meteo next to every place where its data is displayed, and will attribute
every source in the footer.

## Licence

The code is under the [MIT licence](LICENSE). The data keeps the licence of its source (see the table above).
