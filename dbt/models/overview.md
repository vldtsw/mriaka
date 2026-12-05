{% docs __overview__ %}
# mriaka: the dbt project

The weather of Kyiv from 11 open sources, as one equal mean with its spread. Every 20 minutes a GitHub Actions run
downloads the sources that are due, stores them as raw Parquet files, and builds **every table here from zero**
with dbt and DuckDB (a few seconds). The site ([vldtsw.github.io/mriaka](https://vldtsw.github.io/mriaka/)) is
made from the marts.

Open the lineage graph with the round button in the bottom right corner.

## Layers

| Layer | Materialized | What it does |
|---|---|---|
| `staging` (`stg_*`) | view | One per raw source. Names with units, no conversion. Quality flags become columns. |
| `normalized` (`nrm_*`) | table | Common units (°C, mm, hPa, %, m/s). UTC → Kyiv time, Kyiv days (23 and 25 hours at DST changes). |
| `consensus` (`cns_*`) | table | The equal mean of the independent sources, with the lowest and the highest value. |
| `marts` (`mart_*`) | table, contract | What the pages read: now, hours, days, history, normals, on this day, months. |

## The rules of the mean

- **One independent model = one vote**, all with the same weight. The whole ERA5 family is one vote; station
  33345 (NOAA GHCN-Daily, else GHCNh) is one vote.
- The forecast mean: 7 Open-Meteo models + MET Norway. Ensembles are only on "Months".
- History uses the sources that existed on each day: the station from 1881, ERA5 from 1940, NASA POWER from 1981
  (NASA POWER for rain and wind only: its winters are much colder than the station's).
- The weather code is the most common code (a tie goes to the more severe code); the wind direction is a circular
  mean; rain is the mean in mm plus "rain in N of M models" (a wet day is 1 mm or more).
- The normal is the 1991–2020 mean over a ±7-day window; the anomaly is the value minus the normal.

## Tests

Data tests, unit tests for the mean rules, enforced contracts on every mart, singular tests in `tests/`, and
source freshness (a stale source is a warning on the site, not a failed run).

The reasons and the evidence behind these rules: [docs/data-model.md](https://github.com/vldtsw/mriaka/blob/main/docs/data-model.md).

Code: [github.com/vldtsw/mriaka](https://github.com/vldtsw/mriaka) (all rights reserved).
{% enddocs %}
