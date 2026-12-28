"""Ingest raw weather data into data/raw/source=<name>/.

Layers:
- http.py: one shared HTTP client; retry/backoff for every source.
- storage.py: idempotent overwrite of Parquet files. Archives: one file per (source, year).
  Forecasts: one file per source that holds only the newest forecast.
- sources/<name>.py: one module per source. It only builds the request (fetch) and turns the
  response into a DataFrame with an explicit schema (to_frame).
- Settings: config.toml [sources.<name>] for each source, and [providers.<provider>] for what
  the APIs of one provider share (HTTP client, rate limits).

Rules:
- Raw data per source; times in UTC.
- Idempotent: a second run with the same range adds no rows.
- Respect each source's limits; a long backfill prints progress.

Sources (one module each, the contract in sources/__init__.py; the details in docs/sources.md):
- Open-Meteo: open_meteo_archive (ERA5), open_meteo_forecast (7 models), open_meteo_current,
  open_meteo_air_current and open_meteo_air_archive (CAMS air quality), open_meteo_ensemble (GEFS, GEM),
  open_meteo_seasonal_ec46, open_meteo_seasonal_seas5
- others: met_norway, nasa_power, noaa_ghcnh (hourly station), noaa_ghcnd (daily station),
  noaa_ghcnm (monthly station, 1812+), uhmi_climuasd (readings 1856-1880), cgo
"""
