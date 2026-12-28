# Data sources

Every weather source that was evaluated for Kyiv (50.45 N, 30.52 E), with the evidence: `curl` answers, quoted terms
and checks on the real data. Only free access, non-commercial use. Unless a line says otherwise, facts were checked
on 2026-12-03 or 2026-12-04. "Not checked" marks what is still an assumption.

How the sources are combined into one mean is in [data-model.md](data-model.md).

## Summary

| Need | Sources | Votes |
|---|---|---|
| Archive | Open-Meteo Archive (ERA5, 1940+, hourly), NASA POWER (1981+, daily, rain and wind only), NOAA station 33345 (1881+), ЦГО (monthly data and normals); before 1881, for History only: NOAA GHCN-Monthly and UHMI ClimUAsd | station, ERA5, NASA POWER: up to 3 |
| Now | Open-Meteo `current=` (ICON), the other 6 Open-Meteo Forecast models and MET Norway at the time of now | 8 |
| Forecast, 1–16 days | Open-Meteo Forecast (ECMWF IFS, AIFS, GFS, ICON, GEM, JMA, UKMO), MET Norway | 8 |
| Outlook, up to 45 days | Open-Meteo Seasonal EC46, Open-Meteo Ensemble GEFS and GEM | 3 |
| Outlook, 6 months | Open-Meteo Seasonal SEAS5 (monthly anomalies) | 1 |
| Air quality, now and 2013+ | Open-Meteo Air Quality (CAMS Europe, hourly): the value now is on Now, the history is on History (the air by month and hour) | 1 |

- **No source needs an API key.** Six providers are in use: Open-Meteo, MET Norway, NASA POWER, NOAA NCEI, ЦГО, UHMI.
- **One independent model = one vote** ([the rules of the mean](data-model.md#the-rules-of-the-mean)). The KNMI and DMI models on Open-Meteo are probably filled with ECMWF for Kyiv, so they
  are not used (not checked).
- **Not used:** WeatherNext and Ogimet (licence terms, see [below](#evaluated-but-not-used)).
- **Kyiv before 1881** is in use since 2026-12-28; the station's rain gaps are checked, not built yet
  ([below](#older-data-for-kyiv-and-the-stations-gaps-checked-2026-12-28)).

## Archive

### Open-Meteo Archive (ERA5)

- **What:** ERA5 reanalysis, hourly, 50+ variables. Endpoint `https://archive-api.open-meteo.com/v1/archive`.
  ERA5 from 1940 (0.25°), ERA5-Land from 1950 (0.1°), CERRA 1985–2021, ECMWF IFS from 2017 (9 km). All of them are
  one vote (the ERA5 family).
- **Always `models=era5`.** Without it the API gives `best_match`, which moves to IFS from 2017: up to 1.8 °C from
  our ERA5 values.
- **Delay:** the docs say "Daily with 5 days delay"; measured: 6 days. The newest day comes as HTTP 200 with only
  nulls, so `to_frame` drops all-null hours and `lag_days = 5` is safe. The forecast API closes the gap with
  `past_days` (allowed range 0–93).
- **First hours:** ERA5 has no precipitation, snow and weather code for 1940-01-01 00:00–04:00 UTC (the first 5
  hours of the dataset); the other variables are there. Cause not checked (probably accumulated values at the start).
- **Time zones:** with `timezone=Europe/Kyiv` the API applies **one fixed offset to the whole answer** (GMT+2 even in
  summer), and the time stamps carry no zone; only `utc_offset_seconds` shows it (checked on 2024-03-30..04-01 and
  2024-10-26..28: `utc_offset_seconds: 7200`, 24 hours on each date). This is why the pipeline asks for and stores UTC.
- **Its own daily values do not match ours, on purpose:**
  - `precipitation_sum` adds the hours stamped 00:00–23:00 of the day, although an hourly value is the sum of the
    *preceding* hour (docs). We follow the docs (the 00:00 value belongs to the day before), so daily rain differs
    on 16 of 57 days, by up to 0.8 mm (2026-01-02..02-27).
  - `temperature_2m_min/max` are not the min/max of the hourly values: no window of hours matches (closest:
    44/57 and 33/57 days, up to 0.4 °C). Their min is never warmer and their max never colder than the hourly
    values, probably extremes between the hours; the method is not checked.
- **Cost:** full backfill 1940–2026: 87 requests, 2 494 calls, 350 s, 761 856 rows, 13.8 MB on disk (145–161 KB
  per year). The daily 30-day refresh: 2.357 calls.

### NASA POWER

- **What:** MERRA-2 reanalysis, daily, 1981+: t max/min, rain, radiation, wind, humidity. The only second
  reanalysis that is independent of ERA5. No key, CORS allowed, about 3 days of delay.
- **The day is LST** (`time_standard: LST`, local solar time: about UTC+2:02 at 30.52° E), stored as is.
- **Fill value** `-999` (`header.fill_value`); the last ~3 days are always `-999`. Radiation before 1984 has no key
  at all, and `messages` says why.
- **The model changes:** days up to 2026-10-31 came from MERRA-2, from 2026-11-01 from GEOS-IT (one-day requests,
  2026-12-04). GEOS-IT fills the newest month until MERRA-2 arrives about one month after the month ends.
  `header.sources` describes the whole request, not each day. So the daily refresh downloads 70 days, not 30.
- **Backfill 1981–2026:** 46 requests, 106 s, 16 771 days, 0 duplicates, 0 nulls in the main parameters, 0 rows
  that break `T2M_MIN ≤ T2M ≤ T2M_MAX`; 1.1 MB. A 1-second pause between requests: the docs give no rate limit,
  only the code 429 (power.larc.nasa.gov/docs/services/api/).
- **Cold winters:** NASA POWER winter nights are much colder than the station's, so it votes for rain and wind only.
  The evidence is in [data-model.md](data-model.md#nasa-power-votes-for-rain-and-wind-only).
- **Licence:** "There are no restrictions on the use, access, and/or download of data from the NASA POWER Project.
  We request that you cite the NASA POWER Project…", plus CC BY 4.0 (AWS Open Data Registry,
  `datasets/nasa-power.yaml`, line `License`). The power.larc.nasa.gov pages name no licence; they ask for a
  citation (POWER's Reference + Data Reference with version and access date) at docs/referencing/.

### NOAA station 33345 (GHCNh and GHCN-Daily)

Station UKKK / WMO 33345 (GHCNh id `UPI0000UKKK`, GHCN-Daily id `UPM00033345`). Public domain, one file per station
and year (GHCNh) or one file for the whole series (GHCN-Daily), no key.

**GHCNh** (hourly reports):
- A year file has 329 columns, the same in every year; 146 years 1881–2026, no 404; 569 387 rows, 8.7 MB. We keep 15
  variables with their quality codes and `report_type`. Time is UTC (in 2026: only 00, 03 … 21 UTC).
  `REM_Source_Station_ID = "WMO-33345"`.
- **Almost no temperature before 1950:** 1880s–1920s: 0 values (only station pressure); 1930s: 6 years; 1940s: 4
  years. The early temperature series comes only from GHCN-Daily.
- **Raw values kept as the source gives them** (dbt filters them): impossible values 47.2 °C (1933-12-10),
  −46.1 °C (1935-06-16), −45.0 °C (2010-03-07), all with quality code `2` or `"Null"`; the quality code is
  sometimes the text `"Null"` (7 rows), not a real null; `wind_direction = 999` means "direction not defined":
  34 187 rows with speed 0 (calm) and 13 491 with 1–4.6 m/s (variable wind? not checked); "33345 NIL" reports are
  rows with no values (6 in 2026).
- **Missing reports:** in the year before 2026-12-02, 87 Kyiv days miss at least one of the 8 three-hour reports
  (most often 12 and 00 UTC; 2026-03-27…31 and 2026-11-10…12 have none). The NOAA files have the same gaps
  (4 days compared), so the cause is the source. How this shapes the station day is in
  [data-model.md](data-model.md#station-33345-one-vote).
- Delay: about 5 days.

**GHCN-Daily** (daily max/min thermometers):
- 200 387 rows; TMAX, TMIN, TAVG, PRCP, SNWD (1973+). Values are tenths (°C, mm); SNWD is in mm. Quality flags are
  kept (for example SNWD 1501 mm on 1973-01-17 with flag `G`).
- Real daily max/min from 1881; large gaps after 2005 (2010s: TMAX 2 689 days, TMIN 927, PRCP 769; 2024: 308 days
  without TMAX).
- **It stops at 2025-08-24 and will not continue for Kyiv.** All 2025 values for Kyiv have SFLAG `S` = Global
  Summary of the Day (GSOD), and GSOD has ended: the Kyiv GSOD file `global-summary-of-the-day/access/2025/
  33345099999.csv` ends on 2025-08-24, and there are no 2026 GSOD files at all (404 for Kyiv and for New York
  LaGuardia `72503014732`). The successor in GHCN-Daily is SFLAG `2` (Synoptic Summary of the Day v2): 21 Ukrainian
  stations (Zhytomyr, Poltava, Chernihiv…) have data to 2026-11-25, while 11 stations with only `S` (Kyiv, Lviv,
  Odesa, Kharkiv, Dnipro…) end on 2025-08-24. Our raw data matches the source (TMAX 2025-08-24, TMIN 08-23, PRCP
  08-22). NOAA still rebuilds the file every day (`Last-Modified: Thu, 03 Dec 2026 09:13:05 GMT`). Whether Kyiv will
  appear in SSOD v2: not checked. New station days now come only from GHCNh.

**One station in three datasets.** Monthly mean temperature, ЦГО − GHCN-Daily TAVG: 0.00…0.01 °C on average in the
1950s–1990s (max 0.24), 0.25…0.27 in the 1880s–1920s, −0.2…−0.3 from the 2000s. ЦГО − mean of all GHCNh reports:
−0.49…+0.17 (a different way to average the day). Daily TMAX is 0.3–1.2 °C above the highest GHCNh report (the max
thermometer catches the peak between reports). Conclusion: GHCNh, GHCN-Daily and ЦГО are the same station 33345.
ECA&D describes it as an urban station on a hill; ISD/IEM label 33345 as Zhuliany airport, so the series may be
merged (not checked).

### ЦГО (Kyiv Central Geophysical Observatory)

- **What:** the official Kyiv station (WMO 33345, "31. Київ 33345" on the page), monthly values: mean temperature
  since 1881, monthly rain and wind, 1991–2020 normals (mean t 9.0 °C, rain 618 mm), records. Page
  `cgo-sreznevskyi.kyiv.ua/uk/diialnist/klimatolohichna/klimatychni-dani-po-kyievu`.
- **Only HTML tables**, one page, 5 tables: a long table of monthly t 1881–2025, and small tables for 2025 and 2026
  (t, rain, normals). The current year and monthly rain are **only** in the small tables. 2025 is in both and must
  match (the parser checks it). Gaps are `-` (1981: January and the year; 1991: April and the year). Numbers use a
  decimal comma from 2013.
- Parsed with the standard library `html.parser` (no new dependency), tables found by their heading text, not their
  position; downloaded once a month.
- **Terms** (page footer): "Використання матеріалів сайту можливе за умови посилання на джерело інформації" (use is
  allowed with a link to the source). The "Open data" section has only administrative PDFs, no station archive.
- Use: monthly charts and the official normal only; not in the daily mean.

## Now and forecast

### Open-Meteo Forecast

- **Many models in one request** (`models=`): ECMWF IFS, AIFS, GFS, ICON, GEM, JMA, UKMO. The answer is wide:
  `<variable>_<model>` columns; with one model there is no suffix (`temperature_2m`). Grid point (50.5, 30.5).
- **Horizon** (first null hour of `temperature_2m`, request at ~09:30 UTC on 2026-12-04): UKMO 12-11T01 (≈ 6.6
  days), ICON 12-11T13, GEM 12-14T01, JMA 12-14T18, ECMWF IFS 12-18T15 (≈ 14.6 days), AIFS 12-19T06, GFS: all 16
  days. Nulls appear only after the horizon, never in the middle. In ECMWF, AIFS and JMA, rain and the weather code
  end 2–5 hours before the temperature.
- **Cost:** 7 models × 12 variables, `past_days=7`, `forecast_days=16` = 552 hours, 84 columns: 13.8 calls
  (2026-12-05; 12.65 with 11 variables). The same request with `current=` costs 25.3 (twice as much, measured with
  11 variables), so `current=` is a separate request.
- **`precipitation_probability`** (added 2026-12-05, the chance on the icon of Now's hours and days): "Probability of
  precipitation with more than 0.1 mm of the preceding hour. Probability is based on ensemble weather models"
  (open-meteo.com/en/docs). Request of 2026-12-05: 6 of the 7 models have it; `jma_seamless` returns only nulls.
  The values differ per model (8 Dec: ECMWF IFS 94, AIFS 100, GFS 97, ICON 100, GEM 86, UKMO 89 %), so each model
  seems to get its own ensemble (not checked). GEM's and UKMO's probability goes on after their temperature ends
  (GEM to 12-20T23 instead of 12-15T00, UKMO to 12-15T06 instead of 12-12T00); only complete days vote, so these
  hours do not reach the page. Our daily value (the highest hourly chance in the Kyiv day of the hour's start)
  equals the API's own daily `precipitation_probability_max` with `timezone=Europe/Kyiv` for every model on 8 Dec.
  Without `models=` the API gives the ICON values (`best_match`). MET Norway has no probability in our data.
- **`current=` with `models=` returns the value of the FIRST model in the list, not `best_match`.** Without
  `models=` it is `best_match` at another grid point (50.4233, 30.4912), every 15 minutes (`interval: 900`).
  Evidence: no models 0.7 °C / 92 % cloud; `ecmwf_ifs025,gfs_seamless` 0.5 / 100; `gfs_seamless,ecmwf_ifs025`
  0.8 / 13; `models=best_match` 0.7 / 92. So `open_meteo_current` never sends `models=`; it costs 1.1 calls
  (1.2 with `uv_index`, 12 variables, 2026-12-06).
- **`uv_index` has one source: GFS** (added 2026-12-06, the UV row on "Now"). Request of 2026-12-06 with
  `hourly=uv_index` and the 7 models: only `gfs_seamless` has values (72 of 72 hours, max 1.2); the 6 others return
  only nulls. Without `models=` (best_match) the hourly UV equals GFS (08–12 UTC: 0.65, 1.0, 1.2, 1.15, 0.9 in
  both), and `current=uv_index` works (0.55 at 12:30 UTC). So the UV on the page is GFS's value, not a mean of votes.
- **`current=` changes at the quarter hour:** polled once a minute on 2026-12-04, its `time` was 21:15 at 21:29:32 UTC
  and 21:30 at 21:30:32 UTC. So the runs at :17, :37 and :57 each get a value 2–12 minutes old.
- The hourly `weather_code` is "Instant for clouds and fog, preceding hour for precipitation" (open-meteo.com/en/docs).

### MET Norway (yr.no)

- `api.met.no/weatherapi/locationforecast/2.0/compact`: about 9.5 days (90 steps); hourly for about 2.5 days, then
  every 6 hours (only `next_6_hours`); the last step has only instant values. Wind in m/s, pressure in hPa.
- **Terms** (api.met.no/doc/TermsOfService, revision 2026-11-05): a User-Agent with the app name and "a company email
  address or a link to the company website where we can find contact information"; otherwise "you risk being blocked
  without warning". Below 20 requests/s; respect `Expires`; send `If-Modified-Since` = the previous `Last-Modified`;
  coordinates with at most 4 decimals (5+ → 403). CC BY 4.0.
- Our User-Agent: `mriaka/<major.minor> (+https://github.com/vldtsw/mriaka)` (the repo link is the contact); the
  version comes from the package (`src/mriaka/ingest/http.py`).
- Measured: `Expires` = `Last-Modified` + 30 minutes.
- Weather is a symbol (`lightsnow`, …), not a WMO code. The mapping uses MET's official list (github.com/metno/
  weathericons, `weather/legend.csv`, 41 symbols).

### More votes for "now" (research, 2026-12-04)

- **Open-Meteo `current=` without `models=` is ICON.** At 21:15 UTC, `best_match` and `models=icon_seamless` gave the
  same grid point (50.423317, 30.491209) and the same five values (0.3 °C, 91 %, 86 % cloud, 10.6 km/h,
  1027.5 hPa); the other six models differed. So today's "now" vote from `current=` is the ICON vote.
- **The 15-minute values of a model are its hourly values, interpolated.** `minutely_15=temperature_2m` for
  21:00–22:00 UTC: ECMWF IFS −0.0, −0.1, −0.2, −0.2, −0.3 between the hourly −0.0 and −0.3; JMA and GFS the same
  pattern. `current=` with `models=ecmwf_ifs025` at 21:15 = −0.1, the same value. So "now" per model can be computed
  from the stored hourly forecast, with no extra request (checked for 3 models and 1 hour).
- **Built (2026-12-05):** `mart_now` = the equal mean of `current=` (the ICON vote) and the 6 other Open-Meteo models
  and MET Norway, each interpolated on a straight line to the time of `current=` (macro `interpolate`); ICON is not
  taken again from the hourly forecast. Check on the local data at 14:00 UTC 2026-12-04: hourly `icon_seamless`
  0.6 °C = `current=` 0.6 °C; 8 votes, mean 1.01 °C (the old 2-vote mean: 0.75 °C).
- **Sensor.Community** (citizen sensors, `data.sensor.community/airrohr/v1/filter/area=50.45,30.52,15`): 8 outdoor
  temperature sensors within 15 km at 21:21 UTC, newest readings ≤ 5 min old. One sensor (89389) reported
  −140.45 °C. Compared with station 33345 (GHCNh) on 2026-11-28 (8 reports, `archive.sensor.community` day files):
  **all 7 working sensors were warmer**, by +0.3 to +4.6 °C on average, with a small spread per sensor (SD 0.3–0.65 °C).
  The median of the sensors was +0.9 to +2.7 °C above the station. So the raw median is not usable; a per-sensor bias
  learned from the station (which arrives ~5 days later) might be. Only one day is checked.
- **Sensor.Community licence:** the site footer links the "DB Contents License" to the ODC Database Contents
  License 1.0 (opendatacommons.org/licenses/dbcl/1-0/). The licence of the database itself: not checked.

## Outlook (the "Months" page)

| Source | What it gives | Horizon | Cost | Use |
|---|---|---|---|---|
| Open-Meteo Seasonal `ecmwf_ec46` | daily forecast, control + 50 members, weekly anomalies | 45 days; updated daily ~20:30 UTC | 1.0 call | the main source of "Months" |
| Open-Meteo Ensemble: GEFS 0.5°, GEM | daily members: GEFS control + 30 (to ~34 days), GEM control + 20 (36 days) | 35 / 39 days; `forecast_days=46` → "Allowed range 0 to 36" | 66.86 calls for 5 daily variables, 36 days (members count) | second and third vote next to EC46 |
| Open-Meteo Seasonal `ecmwf_seas5` | monthly anomalies of t and rain | 6 months; updated on the 5th | 1.0 call | the "next 6 months" block |

- EC46 and SEAS5 use grid point (50.445, 30.414); the Ensemble uses (50.5, 30.5).
- Sample: `monthly=temperature_2m_anomaly&models=ecmwf_seas5_ensemble_mean` → `[1.3,1.6,2.1,1.0,1.0,0.3]`
  (December 2026 – May 2027).
- SEAS5 rain is mm for the whole month (about 50 mm in winter; the ЦГО normal for December is 47 mm). Its "usual" is
  ECMWF's own model climate, not the 1991–2020 normal; the page says so.
- The ECMWF Ensemble is not used: it would be a second ECMWF vote.

## Air quality

Open-Meteo Air Quality API, `https://air-quality-api.open-meteo.com/v1/air-quality`, checked 2026-12-28. **A model, not a
sensor:** the CAMS European air quality ENSEMBLE (Copernicus), about 11 km, grid point (50.5, 30.5).

- **Always `domains=cams_europe`.** `cams_global` has data only from 2022-08-04; `auto` gave the same yearly figures as
  `cams_europe`.
- **Updates:** one new run a day, about 11:30 UTC, 4 days ahead (`cams_europe/static/meta.json`). The values are hourly
  (`interval` = 3600), so an hourly download is enough.
- **History from 2013-01-01** (an earlier `start_date` is "out of allowed range"). In the backfill 2013–2026: 122 616
  hours, no gaps, no duplicates, 2 MB, 511 calls. The index, PM2.5, PM10, NO₂ and O₃ are there from 2013, SO₂ and CO
  from 2016, dust and ammonia from 2018, pollen from October 2020 (only in its season until 2023).
- **`european_aqi`** is the worst of the single-pollutant indices: 0–20 good, 20–40 fair, 40–60 moderate, 60–80 poor,
  80–100 very poor, above 100 extremely poor (docs). It uses 1-hour concentrations: PM2.5 on the bands
  0–5–15–50–90–140 µg/m³ reproduces its index with a mean difference of 0.23 points; the older bands or a 24-hour mean
  miss it by 4.8–9.3.
- **2018 must not be compared with other years** (checked 2026-12-28 against 4 points 45–65 km around Kyiv). The extra
  of the Kyiv cell over them is 7–14 µg/m³ of PM2.5 in every month of 2018, against 1–4 in 2017 and 2–5 in 2019–2020.
  It is there for SO₂ too, but not for NO₂, and it begins and ends with the calendar year. Weather does not do that;
  probably the model got other emissions for 2018 (its documentation was not readable, so not confirmed). No ground
  measurements of 2018 were found to compare with.
- **2022 is not "the war" either:** the extra NO₂ of Kyiv fell already in January 2022 (6.7 against 10.6 a year before),
  before the invasion. October 2023 (reanalysis → forecasts): no step in PM2.5, NO₂ lower (13.0 → 8.8), cause not checked.
- **Attacks and their fires are not in the model.** On 2026-07-03, after the large attack, seven Sensor.Community sensors
  near Kyiv rose in the morning, five of them to 37–79 µg/m³ (hourly PM2.5); the model had at most 17. On 24 known days of
  attacks and fires (2020–2025) the model's daily mean is not regularly higher than on the 60 days around them. Smoke needs
  sensors: `archive.sensor.community/<date>/<date>_sds011_sensor_<id>.csv` (older years: `/<year>/<date>/….csv.gz`). A few
  sensors can miss a fire: two of them showed nothing on 2025-06-10 and 06-17, when a study with 94 sites
  (doi.org/10.3390/urbansci9110477) found local peaks.
- **Credit:** the docs ask to name the "CAMS ENSEMBLE data provider" and Open-Meteo; the CAMS data is under CC BY 4.0
  (ads.atmosphere.copernicus.eu/licences/cc-by). Both belong in the Open-Meteo credit (config.toml).

## Open-Meteo terms and budget

- **Non-commercial only:** "You may only use the free API services for non-commercial purposes." (/en/terms)
- **Limits:** "Less than 10'000 API calls per day, 5'000 per hour and 600 per minute." (/en/terms);
  "300.000 calls / month" (/en/pricing).
- **Fractional calls:** "2 weeks of data with 15 weather variables will be calculated as 1.5 API calls" (/en/pricing);
  the header `X-RateLimit-Cost` gives the real cost of each request. The archive backfill pauses `cost × 0.12 s`
  after each request (600 calls/minute with a 20 % margin).
- **Licence:** CC BY 4.0: credit the source, link the licence, "indicate if changes were made", and "You must include
  a link next to any location Open-Meteo data are displayed" (/en/licence).
- **CORS:** with an `Origin` header the answer has `access-control-allow-origin: *`.
- **Daily budget** (measured `X-RateLimit-Cost`): Forecast 24 × 13.8 ≈ 331 + current 72 × 1.1 ≈ 79 (every run,
  every 20 minutes) + archive 2.4 + Ensemble 66.9 + EC46 1.0 + air quality 24 × 1.0 + 3.0 ≈ **507 of 10 000 calls a day (5.1 %)**; SEAS5 once a month.

## Evaluated but not used

| Source | What it would add | Why not now |
|---|---|---|
| **WeatherNext 3** (Google DeepMind, via Open-Meteo `models=google_weathernext3_ensemble_mean`, 15 days, 384 hours checked) | an AI model independent of ECMWF and GFS; a forecast archive from 2024 for accuracy checks (GCS bucket `weathernext3_statistics_spatial`, access form) | Its real-time terms treat raw values (even "colouring, formatting … sub-setting") as "unmodified" data that may not be shown publicly; only data older than 1 hour is CC BY 4.0. It could be used only inside the mean, and its raw values could not go to the public `data` branch. Waiting for an answer from Google. |
| **Ogimet** (raw SYNOP of station 33345, every 1–3 hours, ~2000 → today) | the last ~5 days of the station before GHCNh has them | "Los partes meteorológicos codificados son copyright del organismo o institución de cada país": the copyright of raw SYNOP is not clear; it needs a SYNOP decoder; a link to Ogimet is required and bulk downloads are not wanted. The config has it with `enabled = false`. |
| **METAR of Zhuliany** | real-time station data | Stopped on 2022-02-26. So "now" comes from models, and the station is for the archive. |
| **Copernicus C3S seasonal** | a multi-model monthly consensus (ECMWF, UKMO, Météo-France, DWD, CMCC, NCEP, JMA, ECCC) | needs an account and a token, GRIB/NetCDF, a request queue. Later. |

## Google observations: PARDIG and SatWeave (read 2026-12-18)

Two open data sets from Google DeepMind and Google Research, next to WeatherNext
(developers.google.com/weathernext/guides/pardig, …/satweave). These are observations, not a forecast, so they do
not change the WeatherNext forecast terms ([above](#evaluated-but-not-used)).

| | PARDIG (rain) | SatWeave (satellite) |
|---|---|---|
| Data | precipitation rate (`precipitation`, m/h), an AI estimate trained on NASA/JAXA GPM | 17 bands from GOES-East/West, Meteosat 0° and IODC, Himawari: reflectance (%) and brightness temperature (K) |
| Grid, step | 0.1° (~10 km), global; every 15 minutes | 0.1° (~10 km), global; every 30 minutes up to 2025, every hour from 2026-01-01 |
| History | LR: 1999 → 2023 (static); NRT: 2016-01-01 → now | 2016-01-01 → now |
| Delay (from the page) | NRT is updated after each ECMWF HRES run (00/06/12/18 UTC): "~2-8 hours", "~5 hours average" | "around 1 hour" |
| Kyiv | covered | 11 of 17 bands, among them 11.2 µm infrared (the page's band table); 470, 509, 1370, 2250, 6900 and 10400 nm are NaN in the Meteosat sectors |
| Where | `gs://pardig_1/` (Zarr v3), also Earth Engine `projects/gcp-public-data-weathernext/assets/PARDIG_1_NRT` (static) | `gs://satweave_1/` (Zarr v3) |
| Licence | CC BY 4.0, no access form | CC BY 4.0 (Meteosat data: EUMETSAT, CC BY 4.0), no access form |

- **Access without an account (checked 2026-12-18):** an anonymous listing of both buckets
  (`storage.googleapis.com/storage/v1/b/<bucket>/o`) returned HTTP 200. So a GitHub Actions run could read them
  without a Google key, and CC BY 4.0 allows the public `data` branch (credit on the Sources page).
- **Not for "now":** the PARDIG delay of hours makes it no radar.
- **Possible uses:** SatWeave as a cloud layer for the Map page (below); PARDIG as rain history for Kyiv, and as the
  "fact" for rain when the accuracy of the forecasts is checked. Not X: PARDIG-NRT takes ECMWF HRES as an input, so as
  a "fact" it may favour ECMWF, like ERA5 (not checked).
- **Not checked:** the Zarr chunk layout (how many bytes one Kyiv point or a Ukraine window costs per run), the real
  delay, egress or requester-pays limits.

## Later: a map of rain and wind

A "Map" page (animated rain, wind particles, temperature, clouds around Kyiv) is not in the first version.
Candidates, all **not checked** unless marked:
- OpenWeatherMap Maps: rain, wind and cloud tiles are in the free plan (openweathermap.org/price: Free "… Air
  Pollution, Maps and Geocoding").
- Google SatWeave (clouds, ~1 hour late) and PARDIG (rain, hours late): open, see
  [above](#google-observations-pardig-and-satweave-read-2026-12-18).
- Wind particles: Leaflet + `leaflet-velocity` with a U/V wind grid from GFS or Open-Meteo, converted to JSON in the
  pipeline (whether Open-Meteo gives a grid in a usable way: not checked).
- RainViewer radar tiles; the Windy Map Forecast API (the Windy Point Forecast API is paid).

To check before the start: tile limits, attribution, speed on a phone, radar coverage of Ukraine.

## Older data for Kyiv and the station's gaps (checked 2026-12-28)

What the site had before this check: the station's daily max, min and rain from 1881 (GHCN-Daily, large gaps after 2005, ends
2025-08-24; GHCNh fills most temperature gaps), its monthly mean from 1881 (ЦГО), ERA5 from 1940 and NASA POWER from
1981 ([Archive](#archive)). In the pipeline since then: GHCNm v4 and
ClimUAsd-stn.v2; the others are not.

| Source | What it adds for Kyiv | Quality | Terms | Recommendation |
|---|---|---|---|---|
| **GHCNm v4** (NOAA) | monthly mean, 1812–May 1845 and 1854–today | joins ЦГО at 1881 with no step | no limit on the use found; asks for a citation | **In use:** the warming stripes of 1814–1844 and 1854–1880, with a visible gap |
| **ClimUAsd-stn.v2** (UHMI) | readings 3–4 times a day, 1812–1819, 1823–1825, 1837–1841, 1856–1880 | 1856–1880 good; the dates of 1812–1825 are 12 days late | free "for scientific research"; the paper is CC BY | **In use:** 1856–1880 for the records "on this day", only on days with no other station data |
| **ECA&D**, station 252 | daily rain 2006–2012 (1 944 days); almost no new temperature days | temperature good; rain before the 1950s too low | "strictly for use in non-commercial research and education projects only" | **Ask eca@knmi.nl first**, then only rain 2006–2012 |
| **ClimUAd** (UHMI) | 0.1° grid, daily max, min, mean, rain, 1946–2020 | data not checked | not found | Fallback for rain 2013–2020 |
| **20CRv3** (NOAA) | a model, every 3 hours, from 1806 | not checked: the PSL server did not answer in 45–50 s | not checked | Only to verify old readings |
| **HCLIM** (PANGAEA 940724) | monthly series | Kyiv not looked up; GHCNm already covers these years | CC BY 4.0 | No |
| **HadISD** | hourly, from 1932 | the same station; ends 2025-08-24 like GHCN-Daily | not checked | No |
| **Berkeley Earth** | monthly | not checked: the site answered 403 | not checked | No |

Not candidates: Ogimet (licence, [above](#evaluated-but-not-used)); Meteostat probably repackages the NOAA data
under CC BY-NC (not checked).

### GHCNm v4

- `ncei.noaa.gov/pub/data/ghcn/v4/ghcnm.tavg.latest.qcu.tar.gz` (46 MB, all stations, rebuilt daily), fixed-width
  text, id `UPM00033345`, hundredths of °C. `qcu` = unadjusted, `qcf` = adjusted for breaks; `qcu` was checked.
- **Coverage before 1881:** every month from February 1812 to May 1845, nothing until the end of 1853, every month of
  1854–1880.
- **Against ЦГО** (ЦГО − GHCNm): −0.01 °C in 1881–1884, −0.12 in 1885–1889, then −0.2 to −0.5 per decade. So the years
  before 1881 join the ЦГО series without a correction, but the two must not be mixed after 1885.
- **Wrong values exist:** July 1813 = 56.8 °C (the readings of ClimUAsd give about 18 °C); August 2026 = 26.5 °C against
  22.6 °C at ЦГО. NOAA's quality flag marks both ("R" and "S").
- **In use for** the warming stripes and the chart of the year means before 1881 (`mart_stripes_yearly`): the 58 years with 12 months without a flag.
- **Terms:** the metadata page (NCEI C00950) asks to cite Menne et al. 2017, doi:10.7289/V5XW4GTH; no limit on the use
  was found there (2026-12-28).

### ClimUAsd-stn.v2 (Ukrainian Hydrometeorological Institute)

- `uhmi.org.ua/data_repo/ClimUAsd-stn.v2.zip` (23 MB): the digitised earliest readings of 12 Ukrainian stations,
  1808–1880, as SEF text files (`sef/UA-UHMI_Kyiv_*_ta.tsv`, `_p.tsv` for pressure) and Excel, with a metadata PDF.
  Values are in °C, times in UTC; the `Meta` column keeps the original value (°R before 1870), time and date.
  Cite doi.org/10.15407/uhmi.report.04.2025 and doi.org/10.1002/gdj3.70050.
- **Kyiv** (50.45 N, 30.50 E, 183 m; "not relocated during 1812-1880"): 46 354 temperature readings; pressure from
  1837. Local hours: morning / midday / evening (1812–1825), 6, 14, 22 (1837–1841), 7, 12, 14, 21 (1856–1869), 7, 13, 21
  (1870–1880).
- **The dates of 1812–1825 are 12 days late.** The authors converted them from the Julian calendar, but the originals
  seem to be Gregorian already. Use `orig.date` for these years:

  | Check, 1812–1825 | Dates as in the file | `orig.date` (12 days earlier) |
  |---|---|---|
  | months more than 1 °C away from GHCNm (without July 1813) | 86 of 116 | 2 of 117 |
  | daily correlation with Kherson, 1812–1819 | −0.12 | 0.59 |
  | daily correlation with Poltava, 1823–1825 | −0.08 | 0.41 |
  | monthly correlation with Warsaw / Vilnius (GHCNm) | 0.42 / 0.46 | 0.74 / 0.73 |

  Prague (ECA&D) agrees: the best match is at −13 days there and at −1 day in 1837–1880. From 1837 on the dates are
  right. Not X: a mean of ClimUAsd and GHCNm for these years, because it would mix right dates with wrong ones.
- **Not for monthly means:** the mean of the readings is above GHCNm by 0.25 °C in 1870–1880 (the reading hours explain
  about 0.2, from ERA5 1991–2020) and by 0.88 °C in 1856–1869 (the hours explain about 0.2; the rest is unknown).
- **For the records "on this day" (1856–1880, 9 068 days):** a third choice after GHCN-Daily and GHCNh, only for a day
  with no other station data (today all of them: the station starts on 1881-01-01). A reading is never above the
  day's real max or below its real min, so a record from it can only be too cautious.

  | Check | Result |
  |---|---|
  | calendar days that change | 64 of 366: 13 record highs, 53 record lows (two days get both) |
  | size of the change | lows: median 2.3 °C, 39 of 53 by at least 1 °C; highs: 0.1–1.8 °C, 5 of 13 by at least 1 °C |
  | what the reading hours miss (ERA5 1991–2020, monthly averages) | the min is 0.2–0.7 °C too high, the max 0.4–1.7 °C too low |
  | are the lows real | on 47 of 53, a neighbour (Poltava, Luhansk, Kamianets-Podilskyi) was also more than 5 °C below its usual minimum of that day |
  | digitising errors | one clear one among the candidates: 1871-04-10 13:00 = −12.5 °C between 5.1 and 7.5 (a lost sign) |

  The coldest value becomes −33.1 °C (1868-01-27) instead of −32.2 °C. The 6 lows no neighbour confirms were checked by
  hand (2026-12-28): 1862-01-13, 1864-05-05, 1870-12-20, 1870-12-21 and 1876-01-01 stay, the cold lasts 3–4 readings
  and the days around it; 1858-04-23 (0.1, −3.1, 4.0, −3.1) is left out. Not for the chart "today among the
  years": its max would be too low against the later years.

### ECA&D (station 252)

- `knmi-ecad-assets-prd.s3.amazonaws.com/download/ECA_blend_{tx,tn,tg,rr}.zip` (tx: 839 MB, all stations). The server
  supports range requests, so one station file can be read without the whole zip. Tenths of °C and mm, 1900–2012; no
  valid value after 2012.
- **Temperature: little to gain.** GHCN-Daily misses 1 158 max and 1 410 min of 2006–2012 that ECA&D has, but GHCNh
  already fills them: only 4 max and 1 min are missing in `mart_station_daily`. ECA&D would only replace 3-hourly
  extremes with thermometer ones. On common days it equals GHCN-Daily on 99.5–100 % before 2006 and 87–89 % after.
- **Rain: 1 944 missing days of 2006–2012**, which ERA5 stands in for today. The year sums are plausible (449–743 mm).
  Open: on the 613 common days of 2006–2012 only 42 % are equal (correlation 0.91, no day shift); find out why first.
- **Not the rain before the 1950s:** 390–470 mm a year against 590–670 mm in GHCN-Daily, with 0 on many wet days.
- **Policy** (ecad.eu/documents/ECAD_datapolicy.pdf): non-commercial research and education only; it says nothing
  about passing on copies, so ask before the data goes to the public `data` branch.

### ClimUAd (Ukrainian Hydrometeorological Institute)

- 7 385 grid points from 178 homogenised stations, CSV, 1946–2020; the page's download button leads to a Google Drive
  folder, so an automatic download is not simple. Cite doi.org/10.15407/uhmi.report.03.
- A grid made from stations (Kyiv's is probably among them), so not an independent vote.
