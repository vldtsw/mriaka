# Mriaka

[![ci](https://github.com/vldtsw/mriaka/actions/workflows/ci.yml/badge.svg)](https://github.com/vldtsw/mriaka/actions/workflows/ci.yml)
[![pipeline](https://github.com/vldtsw/mriaka/actions/workflows/pipeline.yml/badge.svg)](https://github.com/vldtsw/mriaka/actions/workflows/pipeline.yml)

*A puddle-sized data lake for Kyiv weather.* (*мряка*, "mriaka", is Ukrainian for drizzle.)

A fast, mobile-first weather site for **Kyiv** that combines 15 free sources into one consensus
forecast, with a long climate archive (back to 1814). There is no server: a scheduled data pipeline
(Python + DuckDB + dbt) precomputes everything, and GitHub Pages serves static files at no cost.

**Stack:** Python 3.12, `uv`, `httpx`, Polars, Parquet, DuckDB, dbt-core + dbt-duckdb, `pytest`, `ruff`, `mypy`,
`sqlfluff`; Jinja2, Tailwind CSS v4, Apache ECharts 6; GitHub Actions, GitHub Pages, a Cloudflare Worker. Why each:
[architecture](docs/architecture.md#stack).

- **Live site:** https://vldtsw.github.io/mriaka/ (the weather now every 20 minutes, the forecast every hour)
- **How it works:** https://vldtsw.github.io/mriaka/how-it-works.html (the pipeline on one page)
- **dbt docs:** https://vldtsw.github.io/mriaka/docs/ (every model, column and test, and the lineage graph)

> **Status: work in progress, close to the first full version.** Every source and every page below is live.

## What the site shows

<p>
  <img src="docs/screenshots/now.webp" width="200" alt="Now: the temperature on its sky over the Kyiv skyline, the next hours, the sun card, tomorrow, wind, pressure and humidity">
  <img src="docs/screenshots/months.webp" width="200" alt="Months: the 45-day outlook against the normal, a daily chart of highs and lows, then week by week">
  <img src="docs/screenshots/history.webp" width="200" alt="History: the record low and high of this day as a scale with the normal and today, today's place among the years, and the same for rain and snow">
</p>

*Phone screenshots of the three main pages, 16 December 2026.*

| Page | Content |
|---|---|
| **Now** | The weather now, the next 12 hours as weather over the city, the sun and the moon, tomorrow; a tap opens the next 7 days as columns with a bar from min to max |
| **Months** | The next 45 days week by week against the normal (EC46, GEFS, GEM), 6 months ahead (SEAS5) |
| **History** | This day in history (temperature since 1856, rain since 1881): records, normal, today's place among the years; the day's length over the year; the last 12 months, the warming trend, stripes of temperature (since 1814) and rain, the seasons then and now, the air by month and hour |
| **Sources** / **How it works** | Every source with its licence; the pipeline and the rules of the mean |

On a phone the site installs as an app (PWA) and works offline ([front end](docs/frontend.md#pwa)).

## Architecture

```mermaid
flowchart TB
    CRON(["⏱ <b>Cloudflare Worker</b><br/>every 20 min · :17 :37 :57"])

    subgraph SRC["15 free sources · each downloaded only when it is due"]
        direction TB
        S1["<b>Now</b><br/>Open-Meteo current<br/>MET Norway<br/><i>every run</i>"]
        S2["<b>Forecast</b><br/>Open-Meteo<br/>7 models<br/>air quality now<br/><i>hourly</i>"]
        S3["<b>Months ahead</b><br/>EC46 · GEFS · GEM<br/>SEAS5<br/><i>daily · monthly</i>"]
        S4["<b>Archives</b><br/>ERA5 · NASA POWER<br/>NOAA 33345 · ЦГО · UHMI<br/>air quality<br/><i>daily · monthly</i>"]
    end

    subgraph RUN["GitHub Actions · pipeline.yml"]
        direction LR
        ING["<b>1 · ingest</b><br/>Python · httpx<br/>Polars"]
        RAW[("<b>2 · data branch</b><br/>raw Parquet<br/>per source")]
        DBT["<b>3 · dbt build + tests</b><br/>staging → normalized<br/>→ consensus → marts"]
        WEB["<b>4 · export + build</b><br/>JSON · Jinja2<br/>Tailwind · ECharts"]
        STOP{{"a test fails:<br/>the run stops, the site<br/>keeps the last good data"}}
        ING --> RAW --> DBT --> WEB
        DBT -.-> STOP
    end

    SITE(["<b>5 · GitHub Pages</b><br/>4 pages · PWA · dbt docs"])

    CRON -. workflow_dispatch .-> RUN
    SRC --> RUN
    RUN --> SITE

    classDef src fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef step fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef store fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef site fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef warn fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    classDef trigger fill:#f1f5f9,stroke:#64748b,color:#1e293b
    class S1,S2,S3,S4 src
    class ING,DBT,WEB step
    class RAW store
    class SITE site
    class STOP warn
    class CRON trigger
    style SRC fill:transparent,stroke:#0284c7,stroke-dasharray:4 3
    style RUN fill:transparent,stroke:#7c3aed,stroke-dasharray:4 3
```

The Worker starts the run because GitHub's own `schedule` never fired here
([why](docs/architecture.md#why-a-cloudflare-worker-starts-the-run)). dbt builds every model from zero on each run.
Step by step: [architecture](docs/architecture.md#overview).

### Key decisions

Each one with its reason and evidence in the docs:

- **No server:** one city, so everything is computed in advance and the site is static files.
- **Raw data per source, unchanged:** a new rule needs no new download ([storage](docs/architecture.md#storage-raw-parquet-one-file-per-year)).
- **Idempotent ingest** with three refresh patterns for late data ([idempotency](docs/architecture.md#idempotency-three-refresh-patterns)).
- **Missed runs catch up** at the next run ([schedule](docs/architecture.md#schedule-and-catch-up)).
- **One failed source does not stop the site:** the page shows a warning ([red or green](docs/architecture.md#github-actions)).
- **CI runs dbt on a small sample** of real raw data, so a source outage never turns CI red ([CI](docs/architecture.md#ci)).
- **Python computes, the browser draws:** chart settings come as JSON ([charts](docs/frontend.md#charts)).

## How the average is calculated

One independent source = one vote, a Kyiv day per model first, then the mean with the models' range next to it.
All rules with evidence: [data model](docs/data-model.md#the-rules-of-the-mean).

## Docs

| Document | What is in it |
|---|---|
| [Architecture](docs/architecture.md) | Pipeline, ingest and storage, schedule, the Worker, Actions security, CI, the stack |
| [Data model](docs/data-model.md) | dbt layers, Kyiv days, the rules of the mean, normals, data quality, tests |
| [Data sources](docs/sources.md) | Every evaluated source with evidence: limits, licences, quirks; sources not used and why |
| [Front end](docs/frontend.md) | Pages, the design system, charts, the PWA, the phone check |
| [Operations](docs/operations.md) | Health checks, the Cloudflare Worker token, regular tasks, risks |
| [dbt docs](https://vldtsw.github.io/mriaka/docs/) | Every model, column and test, and the lineage graph ([front page](dbt/models/overview.md)) |

## Run locally

Run every command from the project root (the code reads `config.toml`).

```bash
uv sync                                    # install the environment
uv run pytest                              # tests (HTTP is mocked with respx; fixtures are real API answers)
uv run ruff check && uv run ruff format --check   # lint and format the Python code
uv run mypy                                 # type-check the Python code (src, tests)
uv run sqlfluff lint dbt/models dbt/tests  # lint the SQL

# The scheduled run (GitHub Actions, every 20 minutes): every source that is due now.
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
uv run python -m mriaka.build --measure    # the measured numbers of How it works (CSS and site size)
uv run python -m http.server -d site
uv run scripts/screens.py                  # every page on 11 phones: a text report (fits, overflow, errors) + screenshots
```

Without the full history, run dbt on the CI sample: copy `tests/fixtures/dbt_raw` to `data/raw` and add
`--vars '{normal_first_year: 2025, normal_last_year: 2025}'` to `dbt build`. Remake the sample with
`uv run python scripts/make_dbt_sample.py` when the schema of a raw source changes.

All settings (city, storage path, source settings and limits, credits) are in [`config.toml`](config.toml). No
source needs an API key.

## Project layout

```
config.toml                          # city, storage, one section per provider and per source
.github/workflows/pipeline.yml       # the run every 20 min: ingest -> data branch -> dbt -> site -> GitHub Pages
.github/workflows/ci.yml             # every push: ruff, mypy, pytest, sqlfluff, dbt on the sample
trigger/worker.js                    # Cloudflare Worker: starts the run via the GitHub API
scripts/
  push_data_branch.sh                # replace the `data` branch with one commit of data/raw
  tailwind.sh                        # the pinned Tailwind CLI -> site/static/app.css
  build_echarts.sh, echarts_entry.js # the custom ECharts build (static/vendor/)
  render_icons.sh                    # the PWA icons from static/icons/icon-lavra.svg
  make_dbt_sample.py                 # the raw-data sample for CI
  screens.py                         # check the built pages on 11 phones (Playwright, Chromium)
src/mriaka/
  config.py                          # load_config(), validate_config()
  ingest/
    __main__.py                      # CLI: python -m mriaka.ingest run | backfill <name>
    runner.py                        # which sources are due, catch-up, one failure does not stop the others
    http.py                          # shared httpx client with retry/backoff
    problems.py                      # the problems of the runs: history, warnings in Actions
    storage.py                       # atomic, idempotent Parquet writes; window replace by key
    open_meteo.py                    # what the Open-Meteo sources share: params, types, UTC check
    sources/<name>.py                # one module per source (11): fetch + to_frame + run
  export.py                          # marts (DuckDB) -> site/data/*.json: Now and its days; runs every page export
  export_common.py                   # what the exports share: reading marts, dbt vars, freshness warnings, JSON
  export_months.py, export_history.py   # the Months and History data
  export_cgo.py                      # History: the official ЦГО monthly series
  charts.py                          # ECharts options as Python dicts -> site/data/charts/*.json -> the pages
  sun.py, weather_codes.py           # sun and moon (astral; full and new moon: Meeus); WMO codes -> labels and icons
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
  _problems.json                     # retries, slow answers and failures of the last two weeks
docs/                                # architecture, data model, sources, front end, operations
  screenshots/                       # the phone screenshots in this README
```

## Data sources and attribution

| Source | Used for | Licence / terms |
|---|---|---|
| [Open-Meteo](https://open-meteo.com/) — Archive (ERA5), Forecast, Ensemble, Seasonal | History, current weather, forecasts | [CC BY 4.0](https://open-meteo.com/en/licence); free API for non-commercial use |
| [MET Norway](https://api.met.no/) | Current weather and forecast | CC BY 4.0 ([terms of service](https://api.met.no/doc/TermsOfService)) |
| [CAMS](https://atmosphere.copernicus.eu/) European air quality (Copernicus, ENSEMBLE), through [Open-Meteo](https://open-meteo.com/en/docs/air-quality-api) | Air quality now; its hourly history since 2013 (the air by month and hour) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [NASA POWER](https://power.larc.nasa.gov/) | History: rain and wind (from 1981) | Cited as described at [power.larc.nasa.gov/docs/referencing](https://power.larc.nasa.gov/docs/referencing/) |
| [NOAA NCEI](https://www.ncei.noaa.gov/) — GHCNh, GHCN-Daily, GHCN-Monthly v4 (station 33345) | Measured history (from 1881; yearly temperature from 1814) | Public domain; [cite GHCN-Monthly](https://doi.org/10.7289/V5XW4GTH) |
| [UHMI](https://uhmi.org.ua/data_repo/ClimUAsd-stn.v2) (Ukrainian Hydrometeorological Institute) — ClimUAsd-stn.v2 | Temperature records of 1856–1880 | Free for scientific research; cite the [data](https://doi.org/10.15407/uhmi.report.04.2025) and the [paper](https://doi.org/10.1002/gdj3.70050) |
| [ЦГО ім. Б. Срезневського](https://cgo-sreznevskyi.kyiv.ua/) (Kyiv Central Geophysical Observatory) | Monthly data and the official 1991–2020 normals | Use allowed with a link to the source |

The footer of every page links the [Sources page](https://vldtsw.github.io/mriaka/sources.html), which has the full
credits and licences.

## Licence

All rights reserved ([LICENSE](LICENSE)): you may read the code, but not copy or use it without written permission.
The ECharts build in `src/mriaka/static/vendor/` and the data keep their own licences.
