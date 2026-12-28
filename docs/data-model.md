# Data model (dbt)

How the raw files become the numbers on the site: the dbt layers, the rules of the mean, and the data-quality
decisions, each with its reason and evidence. The browsable version with every column and the lineage graph is the
[dbt docs](https://vldtsw.github.io/mriaka/docs/). The sources themselves are in [sources.md](sources.md).

## Layers

dbt-duckdb builds **every table from zero** on every run, from the raw Parquet files (read in place through
`meta.external_location`), into one file `data/mriaka.duckdb`; `export.py` then reads the marts from it. The DuckDB
session is `TimeZone: UTC`, because the default zone differs between a laptop and GitHub Actions.

| Layer | Materialized | Models | What it does |
|---|---|---|---|
| `staging` | view | one `stg_<source>` per raw source (15), seed `met_norway_symbols` | Clear names with units (`temperature_c`, `wind_speed_kmh`), no conversion. Quality rules become columns (GHCNh `temperature_is_valid`, GHCN-Daily `passed_qc`). Every hourly model gives `precipitation_start_utc`. |
| `normalized` | table | `nrm_hourly`, `nrm_daily_by_model`, `nrm_daily_station`, `nrm_daily_early_readings`, `nrm_daily_observed`, `nrm_daily_ensemble` | Common units (°C, mm, cm of snow, hPa, %, **m/s**), Kyiv time and Kyiv days, daily values per model and per station, all observed sources in one shape. |
| `consensus` | table | macro `daily_consensus`; `cns_daily_forecast`, `cns_daily_observed`, `cns_hourly_forecast`, `cns_daily_extended` | The equal mean of the independent votes with its low and high. One macro for forecast and past, so the rules live in one place. |
| `marts` | table, enforced contract | `mart_now`, `mart_hourly`, `mart_daily`, `mart_normals`, `mart_station_daily`, `mart_on_this_day`, `mart_rain_daily`, `mart_climate_yearly`, `mart_cgo_monthly`, `mart_cgo_yearly`, `mart_stripes_yearly`, `mart_cgo_seasonal`, `mart_air_month_hour`, `mart_extended`, `mart_extended_weekly`, `mart_seasonal` | What the pages read. |

**Why from zero:** each Actions run starts on a clean machine; at this size a full build is simpler and safer than
a stored database with incremental `merge`. Measured: 107 nodes at the time in 3.38 s inside dbt (`run_results.json`,
2026-12-04; 5.2 s with start-up, 609 MB). Rule: switch to incremental models only if a measured build takes more
than 5 minutes.

**Why dbt-core 1.x and not dbt v2:** the dbt v2 DuckDB adapter is built in, but its driver does not load extensions
(httpfs, parquet, spatial) and some dbt-duckdb features are missing (dbt#14393). Versions that work together:
dbt-core 1.12.8, dbt-duckdb 1.11.1, DuckDB 2.0.1.

## Time: UTC in, Kyiv days out

- **Ingest always asks for and stores UTC** (`timezone=GMT`); `to_frame` refuses an answer with
  `utc_offset_seconds` ≠ 0. Only dbt (the normalized layer) converts UTC → `Europe/Kyiv`, with daylight saving time.
  Why: with a local `timezone`, Open-Meteo applies one fixed offset to the whole answer, so its "local time" is not
  Kyiv time in summer ([evidence](sources.md#open-meteo-archive-era5)).
- **A day is the Kyiv day** (00:00–24:00 `Europe/Kyiv`): 23, 24 or 25 hours. `nrm_daily_by_model.is_complete` = the
  model has every hour of the day (the expected number of hours is the difference between two Kyiv midnights), for
  temperature and for rain. An incomplete model-day does not vote, so a model at the end of its horizon never pulls
  the mean of a day it only half covers. dbt unit tests cover both clock changes and the complete 23-hour day.
- **Rain belongs to the hour it fell in.** Open-Meteo stamps rain at the end of the hour ("preceding hour"), MET
  Norway `next_1_hours` at the start. Each staging model gives `precipitation_start_utc` (Open-Meteo: `time − 1 h`;
  MET Norway: `time`), and `nrm_hourly` derives `precipitation_kyiv_date` from it: one rule for all sources. The
  hourly weather code follows the rain day, because Open-Meteo defines it as "preceding hour for precipitation".
  This is why our daily rain differs from Open-Meteo's own daily sums ([evidence](sources.md#open-meteo-archive-era5)).
- **Daily min/max come from the hourly values**, not from the API's daily variables, because every source can be
  treated the same way.
- **Daily-only sources** (NASA POWER in local solar time, GHCN-Daily on the station's own day) are used as they are.
  The GHCN-Daily day is close to the Kyiv day: TMIN matches GHCNh best for a day that ends at 21:00 UTC (mean error
  0.74 °C), TMAX for 18–21 UTC.
- **Ensemble and EC46 use UTC days** (`open_meteo.member_stats`): a Kyiv day would need the hourly members; a 2–3 hour
  shift does not matter for a 45-day outlook.

## The rules of the mean

- **Equal weights.** Every independent vote has the same weight; the low and high vote are shown next to the mean
  (`_low` / `_high` for t min, t max and rain). No accuracy weights yet.
- **One independent model = one vote.** The ERA5 family is one vote; station 33345 is one vote.
- **Forecast:** 7 Open-Meteo Forecast models + MET Norway. MET Norway's 6-hour steps (after ~2.5 days) do not vote:
  the 00/06/12/18 UTC blocks do not end at Kyiv midnight, so the day is incomplete.
- **Ensembles only on "Months"** (EC46 + GEFS + GEM), never in the 7-day mean (the ECMWF Ensemble would be a second
  ECMWF vote). Only mean / min / max over the members are stored. After day 35–39 only EC46 is left: the page shows
  "sources: 1". `mart_extended_weekly` has only full 7-day weeks.
- **History:** the sources that existed on each day: 1881–1939 the station (1 vote); 1940–1980 + ERA5 (2); 1981+ +
  NASA POWER (3 for rain and wind, 2 for temperature). A jump at 1940 and 1981 is possible; charts show the number of
  sources. `temperature_sources` and `precipitation_sources` are counted separately.
- **Values that cannot be averaged:**
  - weather code: per model and day, the most severe code (the largest WMO code, like Open-Meteo's daily
    `weather_code`: "The most severe weather condition on a given day"); across models, the most common code; a tie
    goes to the more severe one;
  - wind direction: the circular mean (macro `circular_mean_deg`, unit vectors; null when the vectors cancel out, as
    for 90° and 270°); daily wind speed is the mean of the models' daily means, not gusts;
  - rain: the mean in mm plus "rain in N of M" (M = the votes that have rain). A wet day is ≥ 1.0 mm (var
    `wet_day_mm`, the ETCCDI "wet day", R1mm); less is often only model drizzle. A wet hour is ≥ 0.1 mm (var
    `wet_hour_mm`).
  - chance of rain or snow (forecast only): per model and day, the highest hourly `precipitation_probability`
    (the hour belongs to the Kyiv day in which it starts, as rain), the same rule as Open-Meteo's daily
    `precipitation_probability_max`; across models, the equal mean of the votes that have it (`probability_sources`:
    jma_seamless and MET Norway have none). It is in `cns_daily_forecast`, not in the `daily_consensus` macro,
    because the observed days have no chance; `mart_daily` has it null on observed days.
- **Values with one source are not a mean** (`mart_now`): "feels like" and day / night come from Open-Meteo
  `current=`; the UV index too, and it is GFS's value, the only model that has it (added 2026-12-06, evidence in
  [sources.md](sources.md)). The page shows the UV index as a whole number with its WHO level ("1 · Low"; a half
  goes up, `build.uv_text`).
- **Air quality on Now** has one source as well, the CAMS model ([sources.md](sources.md#air-quality)), a second request
  that can fail alone. A value more than 3 hours older than the weather becomes null in `mart_now`, and the page shows
  "–": an old index must not look like the air now.
- **MET Norway symbols → WMO codes:** seed `met_norway_symbols` from MET's 41 symbols. Not exact: the WMO list has no
  sleet (sleet → snow of the same strength) and no thunderstorm with snow (any thunderstorm → 95, heavy → 97). A test
  checks that every symbol in the data has a code.
- **`mart_daily`:** `observed` where the observed consensus has the day, otherwise the forecast fills **every**
  missing day (an anti join, not only the days after the last observed one). The ~6-day archive gap is closed by the
  forecast's `past_days`.

## Station 33345: one vote

**GHCN-Daily first, GHCNh where GHCN-Daily has no day** (2026-12-04; the first design was "GHCNh first").
Evidence from the raw data:
- GHCNh has no temperature before the 1930s and little before 1950; GHCN-Daily has TMAX + TMIN on 3 100–3 650 days per
  decade since 1881.
- TMAX/TMIN are max and min thermometers: TMAX is above the highest GHCNh report by 0.97 °C (1960–1999, ~8 reports a
  day, 12 180 days) and by 0.42 °C (2000–2024, 8 326 days).
- GHCN-Daily has gaps after 2000 and ends on 2025-08-23 ([why](sources.md#noaa-station-33345-ghcnh-and-ghcn-daily)).

**A GHCNh day counts** when the Kyiv day has a valid report in each of the 8 three-hour blocks, **or in 7 blocks when
the 03 and 12 UTC reports are there** (2026-12-04). Why: a simulation on 995 complete days in 2021–2026 (remove one
report): without 12 UTC the day's max is 0.57 °C lower on average (p95 2.0), without 03 UTC the min is 0.69 °C higher
(p95 2.1), without any other hour ≤ 0.17 °C. The 7-block rule added 116 days (5 421 GHCNh days in total, 1965–2026)
and cut the days without station temperature in the last year from 87 to 62; the rest are real gaps in the source.

**With 7 blocks, each value needs only its own report** (2026-12-05): the min the 03 UTC report, the max the 12 UTC
one, so a day without one of them keeps the other value. Why: on 1 415 days with all 8 blocks (2021–2026), removing
12 UTC moved the min by 0.00 °C on average (p95 0.0, largest 0.4), and removing 03 UTC moved the max by 0.001 °C.
NOAA misses the 12 UTC report on ~110 days a year (2025: 113 of 363), for example 4 December of 2024 and 2025. The
rule added 111 days with the min only and 9 with the max only; on 4 December the records now run to 2025, and every
calendar day has a value in 2024 or later (before: 7 days ended in 2021–2023). A day with one value does not vote
in the consensus (`nrm_daily_observed` keeps the station's temperatures only as a pair): otherwise the mean min and
the mean max would come from different sources. It counts in `mart_station_daily` (records, "today among the
years").

**Station rain only from GHCN-Daily PRCP:** GHCNh has only scattered 12-hour sums (2024+: ~570 rows in 3 years). A day
can have rain without temperature, so the station votes only for rain on that day (this brought back 95 rainy station
days in the 2020s, 663 mm). Days with rain only (before 1940, 49 days) do not reach the marts: they have no
temperature.

## NASA POWER votes for rain and wind only

Decision 2026-12-04, after a comparison of three options. Evidence (`nrm_daily_observed`, 1991–2020, mean min / max):

| | NASA POWER | Station (GHCN-Daily) | ERA5 |
|---|---|---|---|
| January | −9.25 / −2.95 | −5.36 / −0.59 | −5.88 / −1.65 |
| December | −6.92 / −1.52 | −4.58 / 0.01 | — |
| July | 15.82 / 26.27 | 16.56 / 26.33 | — |

Why it cannot simply stay in the mean:
- the error is seasonal (winter, mostly nights), so it does not cancel out in an equal mean; it moves the normal to
  one side: with NASA the January normal was −4.29 °C against the official −3.2 °C;
- the last ~3 days have no NASA value yet, so a winter day without NASA, compared with a normal with NASA, would look
  ~1 °C warmer (the same for the forecast and "Months", which use the same normal);
- the other options were worse: keep NASA (a normal up to 1.1 °C colder than ЦГО), or a station-only normal (a day
  from ERA5 + NASA compared with a normal from another set of sources).

The cause is not known. The hypothesis "a coarse ~50 km grid" was tested and rejected: ERA5 is a 0.25° grid without
this error; in summer NASA matches the station; the neighbouring MERRA-2 cells (50.95 N and 31.15 E) have the same
January 2020 (T2M_MIN −8.42 and −7.88 against −8.17); the cell is 128.7 m high, not above the station. A winter bias
of MERRA-2 itself is possible (not checked). No action is needed, because NASA does not vote for temperature.

How: `nrm_daily_observed` sets the NASA temperatures to null (the row stays for rain, wind and `sources`);
`daily_consensus` gives `temperature_source_names`; History names only the temperature sources. The cost: from 1981
the temperature has 2 votes, not 3.

## Normals and records

- **Normal** = the 1991–2020 mean (the WMO standard period) for each of **366 days on the leap year 2000**, over a
  **±7-day window** (across New Year). Why the window: 30 values per day give a saw-tooth curve; ~450 give a smooth
  one. 29 February needs no special rule: its window is 22.02–07.03 of every year (428 values, because 22 years
  have no 29 February).
- **Anomaly** = actual − normal for the same day of the year.
- **The spread of the daily mean** (2026-12-05, for the colour of the Now weather block): `mart_normals` also gives
  `temperature_mean_c` (the normal of (min + max) / 2) and `mean_anomaly_p10_c … _p90_c`, the 10/30/70/90 % points
  (`quantile_cont`) of the anomaly of every day in the same ±7-day window of 1991–2020, each day against the normal
  of its own date. So "much colder" means "as cold as the coldest 10 % of days at this time of year". For 5 December
  (450 days): normal mean −1.13 °C, points −7.17, −1.29, 2.54, 4.96 °C: the spread is not symmetric, cold spells go
  further from the normal than warm ones. A unit test checks the points and the window over New Year.
- **Check against the official normal:** the test `assert_normals_match_the_official_normal` requires every monthly
  normal within 0.75 °C of ЦГО (it runs only with the 1991–2020 vars; on the CI sample it returns 0 rows). After the
  NASA decision the difference is −0.14…−0.51 °C each month (January −3.44 against −3.2); it is largest in summer
  (April −0.51, July −0.50), because ERA5 is cooler than the station in summer (July max 25.32 against 26.33). The
  station's own normal ((t min + t max) / 2) matches ЦГО within 0.1 °C every month.
- **Records "on this day" come only from the station**, not from the consensus: a mean of 2–3 sources is
  smoother than one, so the years with one source (1881–1939) would win the records unfairly. A shared record
  belongs to the first year. The normal next to it comes from the consensus. `mart_station_daily` (one row per
  station day, with its calendar day, 1881+) is the input of the records and of the History chart "today among the
  years" (which uses only the years with both values, as the mean of the two). `last_year` is the newest year with
  a temperature for the day (2025 for 4 December, a year with the min only: see the 7-block rule above).
- **Temperature records also count 1856–1880** (`nrm_daily_early_readings`, 2026-12-28): the lowest and highest of 3–4
  readings a day, only for a day `mart_station_daily` does not have. Readings at fixed hours miss the real extremes,
  so such a record can only be too cautious; in a mean, a normal or "today among the years" the same readings would be
  a bias, so they go nowhere else. The checks and the two excluded errors: [sources.md](sources.md#climuasd-stnv2-ukrainian-hydrometeorological-institute).
- **Warming stripes before 1881 come from NOAA GHCN-Monthly** (`mart_stripes_yearly`): full years only, 1814–1844 and
  1854–1880. The two series agree at the seam (−0.01 °C in 1881–1884) but drift apart later, so NOAA stops where ЦГО
  starts. The trend chart shows the same years; its sentence stays on ЦГО alone.
  ЦГО misses one month in 1981 (January) and 1991 (April): NOAA's month fills it there, shifted by the mean difference
  of the year's other 11 months (error of the year mean on known months: 0.013 °C on average, 0.045 at most).
- **Warming stripes since 1881 come from ЦГО's official year means** (`mart_cgo_yearly`), not from the daily consensus: one
  homogeneous series of one station, while the consensus changes its sources (ERA5 from 1940). Checked 2026-12-04:
  143 years 1881–2025; ЦГО gives no year value for 1981 and 1991 (each misses a month), so `mart_cgo_yearly` has no row; every year
  value matches the mean of its 12 months within 0.05 °C (rounding at the source). The reference is ЦГО's official
  1991–2020 year normal (9.0 °C).
- **The rain of a year splices the station and ERA5** (`mart_climate_yearly`, 2026-12-15). The station's PRCP is
  complete 1881–2005 (365/366 days a year; 1995: 213), then only 43–130 days a year, mostly wet ones (2010s: 78 %
  of the values ≥ 1 mm, earlier 25–28 %), so its sums after 2005 are far too low. A year with at least
  `complete_year_days` station values keeps the station; else ERA5 minus its mean excess over the station on the
  years both are complete (computed in the model, not fixed). Checked 2026-12-14 on 61 common years 1940–2005: ERA5
  +24 mm a year on average, spread of the difference 80 mm, correlation 0.75. Result: 118 station years, 25 ERA5
  years, gaps 1884 and 1938 (no complete station year and no ERA5); the 1991–2020 normal is 583 mm.
- **The rain of this day in every year** (`mart_rain_daily`) uses the same split, the station's day or ERA5's day,
  without an offset (24 mm a year is 0.07 mm a day). A dry day is "under 1 mm", never "0 mm": ERA5 drizzles.
  On the 23 660 common days of 1940–2005 ERA5 had exactly 0 mm on 44 % of the days and the station on 58 %; under
  1 mm: 67 % and 73 %. Before 1940 an incomplete station year gives its days too (1884 and 1938, both without
  January), though it has no year sum. The record of the day stays the station's (`mart_on_this_day`), as for temperature.
- **Hot and ice days** (`mart_climate_yearly`): a hot day has a station max ≥ 30 °C (June–August), an ice day a max
  < 0 °C (December of the year before to February). A season counts only when `complete_season_share` (90 %) of its
  days have a max: since 2022 NOAA often misses the 12 UTC report, and a half winter would show half the ice days.
  Checked 2026-12-15: hot days 11 → 17 a year, ice days 51 → 36, 1882–1911 → 1997–2026. Not "3 hot days in the
  1980s → 21 in the 2010s": the 1980s were the lowest decade (3.3; the 1920s–30s had 13.6), so that pair
  overstates the change.
- **Seasons** (`mart_cgo_seasonal`): ЦГО's monthly means, a season only with its three months; December belongs to
  the next year's winter. The page compares the first 30 years that have all four seasons with the last 30
  (`export_history.seasons_json`), and the change is the difference of the rounded means, so the two numbers
  under it always add up.
- **The air by month and hour** (`mart_air_month_hour`): the mean PM2.5 of each hour of the day in each month, Kyiv
  time, over all years since 2013. 2018 is left out in this model only, because it is false in the source
  ([sources.md](sources.md#air-quality)). Months and hours, not years: the CAMS model changed over the years, so a
  trend of the air would partly be a trend of the model.
- **The trend block** (`export_cgo.trend_chart`, the years of the stripes, 1814+): every year and the mean of the 10 years
  around it, not one straight line: a line over 1881–2025 gives +0.2° per 10 years and hides the speed-up, so the
  sentence gives the straight trend since 1976 too (+0.7° per 10 years; +0.1° before it). 1976 is the least-squares
  best split into two straight lines (each split year 1920–2005 tried, 2026-12-15; 1985 fits as well, 1976 was kept).
  It is a fixed constant (`TREND_BREAK_YEAR`), not found again on each run, so the sentence does not jump when a new
  year moves the best split. The sentence is fitted on ЦГО's years only: over 1814–2025 one line crosses the gap of
  1845–1853 and the cooling of 1814–1844 and gives a weak +0.1° (2026-12-28). A 10-year mean needs 8 of its years (`ROLLING_MIN_YEARS`): the gap of 1845–1853
  breaks the line, and it ends 4-5 years before the last year.

## Data quality

- **GHCNh** (GHCNh documentation, section VI, Table 3 "Legacy Codes"): keep 0 / 1 / 4 / 5 / 9 (passed), A ("flagged
  as suspect, but accepted as good value"), U and an empty code; drop 2 / 3 / 6 / 7 (suspect / erroneous), the
  letters a–z (failed a QC check) and the text `"Null"`. Every impossible value (47.2 °C, −46.1 °C, −45.0 °C …) has
  code 2 or `"Null"`. The empty code: 1 898 values, all from 2026-04-01 (not checked by NOAA yet), −7.8…38.5 °C.
- **GHCN-Daily:** keep only an empty QFLAG ("Blank = did not fail any quality assurance check", readme.txt v3.35).
- **The raw layer keeps the source as it is** (bad values, source codes, `999` wind direction); only dbt filters.
- **Open-Meteo negative rain becomes 0** in staging (`open_meteo_hourly_columns`, 2026-12-05): the forecast of
  5 December 00:17 had `jma_seamless` at precipitation −0.02 mm and snowfall −0.01 cm in six hours of 6 December
  (in the raw file), and the day's −0.12 mm stopped the hourly run at `assert_mart_daily_values_are_sane` (two runs
  failed). Why JMA gives negative values is not checked. A null stays null.
- **Known gaps:** before 1940 the station is the only source, and GHCN-Daily has real gaps (319 days in 1881–1939, for
  example January–February 1916, January 1938); `mart_daily.precipitation_mm` can be null (31 days: January 1884,
  1936-01-31).

## Tests

- **Data tests** (`not_null`, `unique`, `accepted_values`) and **enforced contracts** on every mart.
- **Singular tests** (`dbt/tests/`, 9): no missing day since 1940 (the first ERA5 day; earlier days have real gaps), sane
  values, a sane UV index now, no negative air quality index, 366 normals, the official normal, known MET symbols, one row of current weather, one row
  per year of this day.
- **Unit tests** (15) for the rules that are easy to break without notice: both DST changes, the complete 23-hour day,
  the station rule GHCN-Daily → GHCNh, the consensus rules, the 29 February normal, "now" as the mean of current and
  every model at the time of now, the spread of the daily mean over New Year, this day by year over New Year and with
  too few days, the ЦГО year means against the official normal, the
  readings before 1881 in the records, NOAA's years in the stripes, the air in Kyiv time without 2018. Unit tests of `mart_normals`
  set their own period (`overrides: vars`), so they do not depend on the vars of the run.
- **Source freshness** (`dbt source freshness` on `ingested_at`, `warn_after` only): Open-Meteo current 45 minutes
  (it runs every 20 minutes, so two missed runs), MET Norway and the hourly forecast 1 hour, the air quality now 3 hours (its archive 48), daily 24
  hours, monthly 33 days (run on the 6th; a month ≤ 31 days + 2). A stale source is a warning on the page, never a
  failed run.

**pytest** (110 tests on 2026-12-15; `uv run pytest --collect-only -q` gives the count) keeps only what would reach
the live site unseen without it: data logic (the mean, time zones, thresholds, rounding, missing data), a contract
between parts, a bug that was fixed once. There is no test for a design choice (a colour, a gap, a CSS class, the
order of blocks): the phone check (`scripts/screens.py`) shows those. Two exceptions: the contrast of the design
colours and the scales of the design system. Kept: one "real answer → table" test per source (fixtures are real API
answers, HTTP is mocked with `respx`), plus the UTC check, idempotency, the upsert window (and January with two
years), retry and 400, the "due" rule, the `data` push, the Kyiv day, the Open-Meteo credit, the size of the ECharts
build and the service-worker run minute = the Worker cron. A parametrized test keeps only its edges.

**dbt unit-test pitfalls found on the way:**
- All `expect` rows must have the same keys: dbt takes the columns from the first row, and the values of the other
  rows shift.
- With `format: sql` in `expect`, every column of the model must be given (dict rows may give a subset).
- A skipped unit test is not a passed one: check `SKIP=0`.

## SQL style

`sqlfluff` 4.6, dialect `duckdb`, templater `jinja` (not `dbt`: no database and no `dbt parse` needed; `ref` /
`source` / `var` are sqlfluff stubs, macros come from `dbt/macros`). Four style rules are off, each with its reason in
`.sqlfluff`: RF04 (`year` / `month` / `day` are names in the raw data and contracts), ST07 (`join … using` is
idiomatic in DuckDB), ST06 (column order follows meaning), AM04 (a singular test returns `*`). The first run found 73
issues; after the fixes every table was the same as before after `round(6)` (without rounding they differ by ~1e-15:
DuckDB adds floats in parallel in a different order).
