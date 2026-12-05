"""NOAA GHCNh (Global Historical Climatology Network hourly): the observations of Kyiv Zhuliany, UPI0000UKKK.

Settings: config.toml [sources.noaa_ghcnh] and its provider, [providers.noaa].
Storage: one file per year, source=noaa_ghcnh/year=YYYY/data.parquet; one row per observation time.
License: public domain (NOAA).

What differs from the API sources:
- The source is a file per station and year (Parquet, 329 columns), not an API answer. Only the columns below are
  kept, each with its quality code; the other ~290 columns (sky layers, weather codes, source ids) are not used.
- Measured values, not a model: the time steps are irregular (1881: 3 a day at :58; 2026: every 3 hours; some years
  hourly), and a value can be missing in one row and present in the next.
- The times are UTC: in 2026 every row is at a main synoptic hour (00, 03, ... 21 UTC, the WMO standard).
- It is the WMO station 33345: the remarks of 2026 have REM_Source_Station_ID "WMO-33345". A "33345 NIL" report
  (no data) is a row without any kept value and is dropped (6 rows in 2026).
- Before 1950 most years have only station pressure, no temperature (1890: 1 092 rows, 0 temperatures; 1936 has
  them). The early temperature of the station comes from GHCN-Daily (noaa_ghcnd).
- wind_direction, relative_humidity and visibility are text in the file; they are numbers, cast here. A text that
  is not a number fails, so a new code is seen at once instead of becoming null quietly.
- wind_direction 999 is kept as it is (a code: in the rows checked the wind speed is 0, i.e. calm); dbt decides.
- A whole year is one small file, so the daily refresh downloads the touched years again and overwrites their
  files (storage.refresh_years). A year with no file (404) is "no data", not an error.
"""

from __future__ import annotations

import io
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest.http import get, make_client
from mriaka.ingest.storage import refresh_years, write_partition

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "noaa_ghcnh"

# Static files with no stated limit; a short pause between the years of a backfill (decision 2026-12-04).
PAUSE_S = 0.5

# The variables kept, with their unit in the file (GHCNh documentation names).
VARIABLES = [
    "temperature",  # °C
    "dew_point_temperature",  # °C
    "station_level_pressure",  # hPa
    "sea_level_pressure",  # hPa
    "wind_direction",  # degrees; 999 = a code (see above)
    "wind_speed",  # m/s
    "wind_gust",  # m/s
    "precipitation",  # mm, the time since the previous report
    "precipitation_3_hour",  # mm
    "precipitation_6_hour",  # mm
    "precipitation_12_hour",  # mm (the only precipitation column with values in 2026)
    "precipitation_24_hour",  # mm
    "relative_humidity",  # %
    "visibility",  # km
    "snow_depth",  # mm
]
TEXT_NUMBERS = ["wind_direction", "relative_humidity", "visibility"]

UTC_TIME = pl.Datetime("us", "UTC")
SCHEMA = {
    "time": UTC_TIME,
    **dict.fromkeys(VARIABLES, pl.Float64()),
    **{f"{v}_quality_code": pl.String() for v in VARIABLES},
    "report_type": pl.String(),  # temperature_Report_Type: FM12 = SYNOP, FM15 = METAR, ...
    "source": pl.String(),
    "station_id": pl.String(),
    "latitude": pl.Float64(),
    "longitude": pl.Float64(),
    "elevation": pl.Float64(),
    "ingested_at": UTC_TIME,
}


def url(cfg: dict[str, Any], year: int) -> str:
    src = cfg["sources"][NAME]
    return src["url"].format(year=year, station_id=src["station_id"])


def fetch(client: httpx.Client, cfg: dict[str, Any], year: int) -> httpx.Response | None:
    """Download one year file; None when NOAA has no file for that year (404)."""
    provider = cfg["providers"][cfg["sources"][NAME]["provider"]]
    try:
        return get(client, url(cfg, year), {}, max_retries=provider["max_retries"])
    except httpx.HTTPStatusError as e:
        if e.response.status_code == httpx.codes.NOT_FOUND:
            return None
        raise


def to_frame(content: bytes, cfg: dict[str, Any], ingested_at: datetime | None = None) -> pl.DataFrame:
    """Turn one year file into the kept columns, with the explicit schema; one row per observation time.

    Data quality: every kept column must be in the file; a row where every kept value is null is dropped; text
    numbers must parse; two rows with the same time fail (the checked years have none, 2026-12-04).
    """
    station = cfg["sources"][NAME]["station_id"]
    raw = pl.read_parquet(io.BytesIO(content))
    needed = ["DATE", "STATION", "LATITUDE", "LONGITUDE", "ELEVATION", "temperature_Report_Type"]
    needed += [c for v in VARIABLES for c in (v, f"{v}_Quality_Code")]
    missing = sorted(set(needed) - set(raw.columns))
    if missing:
        raise ValueError(f"{NAME}: the file has no columns {missing}")
    if raw["STATION"].unique().to_list() not in ([station], []):
        raise ValueError(f"{NAME}: the file is for {raw['STATION'].unique().to_list()}, not {station}")

    for column in TEXT_NUMBERS:
        bad = raw.filter(pl.col(column).is_not_null() & pl.col(column).cast(pl.Float64(), strict=False).is_null())
        if bad.height:
            raise ValueError(f"{NAME}: {column} has values that are not numbers: {bad[column].unique().to_list()[:5]}")

    df = (
        raw.select(
            pl.col("DATE").str.to_datetime("%Y-%m-%dT%H:%M:%S", time_zone="UTC").alias("time"),
            *[pl.col(v).cast(pl.Float64()) for v in VARIABLES],
            *[pl.col(f"{v}_Quality_Code").alias(f"{v}_quality_code") for v in VARIABLES],
            pl.col("temperature_Report_Type").alias("report_type"),
            source=pl.lit(NAME),
            station_id=pl.col("STATION"),
            latitude=pl.col("LATITUDE"),
            longitude=pl.col("LONGITUDE"),
            elevation=pl.col("ELEVATION"),
            ingested_at=pl.lit(ingested_at or datetime.now(UTC), UTC_TIME),
        )
        .filter(~pl.all_horizontal(pl.col(VARIABLES).is_null()))
        .sort("time")
    )
    duplicates = df.height - df["time"].n_unique()
    if duplicates:
        raise ValueError(f"{NAME}: {duplicates} rows have the same time as another row")
    if df.schema != pl.Schema(SCHEMA):
        raise ValueError(f"{NAME}: schema {df.schema} does not match the expected schema")
    return df


def download_years(cfg: dict[str, Any], years: list[int], pause_s: float = PAUSE_S) -> list[Path]:
    """Download whole year files and overwrite their partitions (idempotent). Prints progress per year.

    A year without a file (404) or with a file of no rows is skipped with a message, so an empty answer never
    overwrites a stored year; it is an error only when no year has rows.
    """
    src = cfg["sources"][NAME]
    paths = []
    started = time.monotonic()
    with make_client(cfg["providers"][src["provider"]]) as client:
        for i, year in enumerate(years, start=1):
            resp = fetch(client, cfg, year)
            if resp is None:
                print(f"{NAME}: {i}/{len(years)} year={year} no file (404), skipped", flush=True)
                continue
            df = to_frame(resp.content, cfg)
            if df.is_empty():
                print(f"{NAME}: {i}/{len(years)} year={year} the file has no rows, the stored year is kept", flush=True)
                continue
            if (df["time"].dt.year() != year).any():
                raise ValueError(f"{NAME}: the file for {year} has rows of other years")
            paths.append(write_partition(df, cfg["storage"]["raw_root"], NAME, year))
            print(
                f"{NAME}: {i}/{len(years)} year={year} rows={df.height} "
                f"temperatures={df['temperature'].drop_nulls().len()} last={df['time'].max()!s} "
                f"bytes={len(resp.content)} elapsed={time.monotonic() - started:.0f}s",
                flush=True,
            )
            if i < len(years):
                time.sleep(pause_s)
    if not paths:
        raise ValueError(f"{NAME}: no file with rows for any of the years {years}")
    return paths


def backfill(cfg: dict[str, Any], first_year: int, last_year: int) -> list[Path]:
    """Download and store every year in [first_year, last_year] (from start_date at the earliest)."""
    today = datetime.now(UTC).date()
    start_year = date.fromisoformat(cfg["sources"][NAME]["start_date"]).year
    years = list(range(max(first_year, start_year), min(last_year, today.year) + 1))
    print(f"{NAME}: backfill {years[0]}..{years[-1]} ({len(years)} years)", flush=True)
    return download_years(cfg, years)


def run(cfg: dict[str, Any], today: date | None = None) -> list[Path]:
    """The daily run: download again the year file(s) that the last 30 available days touch, and overwrite them."""
    today = today or datetime.now(UTC).date()
    return download_years(cfg, refresh_years(today, cfg["sources"][NAME]["lag_days"]))
