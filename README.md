# Mriaka

*A puddle-sized data lake for Kyiv weather.* (*мряка*, "mriaka", is Ukrainian for drizzle.)

A fast, mobile-first weather site for **Kyiv** that combines many free weather sources into one consensus
forecast, with a long climate archive (back to 1881). There is no server: a scheduled data pipeline
(Python + DuckDB + dbt) precomputes everything, and GitHub Pages serves static files at no cost.

> **Status: work in progress.** Ingest works for Open-Meteo Archive (ERA5, hourly from 1940), Forecast
> (7 models) and current weather, with a scheduled `run` command. The dbt models and the site are next.
> The site is not live yet.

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

One workflow runs every hour (at :17, away from GitHub's busy :00):

1. It checks out the `data` branch, which holds the raw Parquet files from earlier runs.
2. It downloads only the sources that are due: forecasts every hour, archives once a day, and climate
   tables once a month.
3. It replaces the `data` branch with one new commit, so the git history does not grow.
4. dbt builds every table from zero from the raw files and runs the data tests.
5. A build script renders the HTML pages and small JSON files for the charts, and deploys them to GitHub Pages.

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
  for the missing one.

## How the average is calculated

- **Equal weights.** Every independent source has the same weight. The page shows the min–max range next
  to the average.
- **One model = one vote.** Models that are really the same model count once: the whole ERA5 family is one
  vote, and station 33345 is one vote, even though it appears in three datasets.
- **Values that cannot be averaged directly:**
  - weather icon: the most common weather code across the models;
  - wind direction: the circular mean (the mean of 350° and 10° is 0°, not 180°);
  - rain: the mean in mm, plus "rain in N of M models".
- **Days are Kyiv days** (00:00–24:00 `Europe/Kyiv`); raw data is stored in UTC.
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

# Open-Meteo Archive (ERA5): the full history once (one request per year), then the 30-day refresh.
uv run python -m mriaka.ingest backfill --from-year 1940 --to-year 2026
uv run python -m mriaka.ingest refresh

# Look at a raw file with DuckDB (a dev dependency).
uv run python -c "import duckdb; duckdb.sql(\"from 'data/raw/source=open_meteo_current/data.parquet'\").show()"
```

All settings (city, storage path, source settings and limits) are in [`config.toml`](config.toml). No source
needs an API key.

## Project layout

```
config.toml                          # city, storage, one section per provider and per source
src/mriaka/
  config.py                          # load_config()
  ingest/
    __main__.py                      # CLI: python -m mriaka.ingest run | backfill | refresh
    runner.py                        # which sources are due, catch-up, one failure does not stop the others
    http.py                          # shared httpx client with retry/backoff
    storage.py                       # atomic, idempotent Parquet writes; 30-day window replace
    open_meteo.py                    # what the Open-Meteo sources share: params, types, UTC check
    sources/<name>.py                # one module per source: fetch + to_frame + run
      open_meteo_archive.py          #   ERA5, hourly, one file per year
      open_meteo_forecast.py         #   7 models, one row per (model, hour)
      open_meteo_current.py          #   current weather, one row
tests/                               # pytest; fixtures/ holds real API answers
data/raw/                            # not in main (raw data goes to the `data` branch)
  source=<name>/year=YYYY/data.parquet   # archives
  source=<name>/data.parquet         # forecasts: only the newest one
  _runs.json                         # last success of each source
SOURCES.md                           # every evaluated data source, with evidence (in Ukrainian)
```

Planned: `dbt/` (models and tests), `templates/` and `static/` (site), `.github/workflows/` (pipeline and CI).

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
