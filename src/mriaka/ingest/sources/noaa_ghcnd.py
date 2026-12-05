"""NOAA GHCN-Daily: the daily max / min / mean temperature, precipitation and snow depth of station 33345, 1881+.

Settings: config.toml [sources.noaa_ghcnd] and its provider, [providers.noaa].
Storage: one file with the whole series, source=noaa_ghcnd/data.parquet; one row per (date, element).
License: public domain (NOAA).

What differs from the other sources:
- One gzip CSV with the whole station history (~0.9 MB, 200 000 rows), no header, 8 columns: station, date
  (YYYYMMDD), element, value, M / Q / S flag, observation time (format: NOAA ghcnd readme, by_station files).
- Values are integers in tenths: TMAX, TMIN, TAVG in tenths of °C, PRCP in tenths of mm; SNWD is in mm. They are
  converted to °C and mm here, so a raw value never needs the readme to be read.
- The Q flag marks a value that failed a NOAA quality check (e.g. "I" internal consistency, "G" gap check:
  SNWD 1501 mm on 1973-01-17). Flagged values are kept with the flag; dbt decides.
- Long, not wide: one row per (date, element), as in the file.
- For the Kyiv station there is no new date after 2025-08-24, although NOAA rebuilds the file every day (2026-12-03).
  The run prints the last date; the site will show "station data until ...".
- Monthly: the whole file is downloaded again and overwrites the one partition (idempotent).
"""

from __future__ import annotations

import gzip
import io
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest.http import get, make_client
from mriaka.ingest.storage import write_partition

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "noaa_ghcnd"

# Element -> (factor from the file's integer to the stored unit, the stored unit).
ELEMENTS = {
    "TMAX": (0.1, "°C"),
    "TMIN": (0.1, "°C"),
    "TAVG": (0.1, "°C"),
    "PRCP": (0.1, "mm"),
    "SNWD": (1.0, "mm"),
}

CSV_SCHEMA = {
    "station_id": pl.String(),
    "date": pl.String(),
    "element": pl.String(),
    "raw_value": pl.Int32(),
    "m_flag": pl.String(),
    "q_flag": pl.String(),
    "s_flag": pl.String(),
    "obs_time": pl.String(),
}
SCHEMA = {
    "date": pl.Date(),
    "element": pl.String(),
    "value": pl.Float64(),
    "unit": pl.String(),
    "m_flag": pl.String(),  # measurement flag, e.g. "T" = trace of precipitation
    "q_flag": pl.String(),  # quality flag: null = passed every NOAA check
    "s_flag": pl.String(),  # source flag
    "obs_time": pl.String(),  # HHMM, mostly empty
    "source": pl.String(),
    "station_id": pl.String(),
    "ingested_at": pl.Datetime("us", "UTC"),
}


def fetch(client: httpx.Client, cfg: dict[str, Any]) -> httpx.Response:
    src = cfg["sources"][NAME]
    return get(client, src["url"], {}, max_retries=cfg["providers"][src["provider"]]["max_retries"])


def to_frame(content: bytes, cfg: dict[str, Any], ingested_at: datetime | None = None) -> pl.DataFrame:
    """Turn the gzip CSV into one row per (date, element) in °C / mm, with the explicit schema.

    Data quality: the file must be for the configured station and have 8 columns; elements not in ELEMENTS are
    reported and not stored; two rows with the same (date, element) fail.
    """
    station = cfg["sources"][NAME]["station_id"]
    raw = pl.read_csv(io.BytesIO(gzip.decompress(content)), has_header=False, schema=CSV_SCHEMA)
    stations = raw["station_id"].unique().to_list()
    if stations != [station]:
        raise ValueError(f"{NAME}: the file is for {stations}, not {station}")
    other = sorted(set(raw["element"].unique()) - set(ELEMENTS))
    if other:
        print(f"{NAME}: WARNING elements not stored: {other}", flush=True)

    factor = pl.col("element").replace_strict({e: f for e, (f, _) in ELEMENTS.items()}, return_dtype=pl.Float64())
    unit = pl.col("element").replace_strict({e: u for e, (_, u) in ELEMENTS.items()}, return_dtype=pl.String())
    df = (
        raw.filter(pl.col("element").is_in(list(ELEMENTS)))
        .select(
            pl.col("date").str.to_date("%Y%m%d"),
            "element",
            # round: 0.1 * 22 is 2.2000000000000006 in floating point
            (pl.col("raw_value") * factor).round(1).alias("value"),
            unit.alias("unit"),
            "m_flag",
            "q_flag",
            "s_flag",
            "obs_time",
            source=pl.lit(NAME),
            station_id="station_id",
            ingested_at=pl.lit(ingested_at or datetime.now(UTC), pl.Datetime("us", "UTC")),
        )
        .sort("date", "element")
    )
    duplicates = df.height - df.select("date", "element").n_unique()
    if duplicates:
        raise ValueError(f"{NAME}: {duplicates} rows repeat a (date, element)")
    if df.is_empty():
        raise ValueError(f"{NAME}: no rows for {sorted(ELEMENTS)}")
    if df.schema != pl.Schema(SCHEMA):
        raise ValueError(f"{NAME}: schema {df.schema} does not match the expected schema")
    return df


def run(cfg: dict[str, Any]) -> Path:
    """The monthly run: download the whole file and overwrite the one partition (idempotent)."""
    src = cfg["sources"][NAME]
    with make_client(cfg["providers"][src["provider"]]) as client:
        resp = fetch(client, cfg)
    df = to_frame(resp.content, cfg)
    path = write_partition(df, cfg["storage"]["raw_root"], NAME)
    last = df.group_by("element").agg(pl.col("date").max()).sort("element")
    print(
        f"{NAME}: rows={df.height} dates={df['date'].min()!s}..{df['date'].max()!s} bytes={len(resp.content)} "
        f"last-modified={resp.headers.get('Last-Modified')} file={path}",
        flush=True,
    )
    print(f"{NAME}: station data until " + ", ".join(f"{e} {d}" for e, d in last.iter_rows()), flush=True)
    return path
