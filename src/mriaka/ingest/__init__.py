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

Sources (one module each):
- first: open_meteo_archive (ERA5), open_meteo_forecast (7 models + current)
- then:  met_norway, nasa_power, noaa_ghcnh, noaa_ghcn_daily, cgo,
         open_meteo_ensemble (GEFS, GEM), open_meteo_seasonal (EC46, SEAS5)
"""
