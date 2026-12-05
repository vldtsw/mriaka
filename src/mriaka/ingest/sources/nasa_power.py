"""NASA POWER: daily reanalysis values for Kyiv, 1981..today - lag_days. The second reanalysis, independent of ERA5.

Settings: config.toml [sources.nasa_power] and its provider, [providers.nasa_power].
Storage: one file per year, source=nasa_power/year=YYYY/data.parquet; one row per day.
License (checked 2026-12-04): "There are no restrictions on the use, access, and/or download of data from the NASA
POWER Project. We request that you cite the NASA POWER Project" + CC BY 4.0 (AWS Open Data Registry,
datasets/nasa-power.yaml); citation format: power.larc.nasa.gov/docs/referencing/.

What differs from Open-Meteo:
- Daily values only, and the day is the provider's: header.time_standard "LST" (local solar time; Kyiv at 30.52° E
  is UTC+2:02). Stored as it comes (a `date` column and the time standard), not converted: there are no hours.
- Missing values are a fill value (header.fill_value, -999), not null. The last ~3 days are always -999.
- A parameter that does not exist yet is left out of the answer, with a reason in `messages` (solar radiation
  starts in 1984). The column is then null.
- The model behind the values changes at the newest month: on 2026-12-04, days up to 2026-10-31 were MERRA2 and
  days from 2026-11-01 were GEOSIT (one-day requests). GEOS-IT fills the newest days until MERRA-2 arrives, about one
  month after the month ends. header.sources describes the whole request, not each day, so it is stored as
  `request_sources` (a year request in 2026 says "MERRA2,GEOSIT,...").
- A whole year is one cheap request, so the daily refresh downloads the touched years again and overwrites their
  files (storage.refresh_years), instead of a window upsert. The window is REFRESH_DAYS = 70, not 30: a day becomes
  MERRA-2 only ~1-2 months later, and with 30 days the December values would stay GEOS-IT for good.
"""

from __future__ import annotations

import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest.http import get, make_client
from mriaka.ingest.storage import refresh_years, write_partition

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "nasa_power"

# Days that the daily run downloads again: long enough for MERRA-2 to replace GEOS-IT (see above).
REFRESH_DAYS = 70

# The docs give no rate limit (only HTTP 429). One second between the requests of a backfill (decision 2026-12-04).
PAUSE_S = 1.0

UTC_TIME = pl.Datetime("us", "UTC")
LINEAGE_SCHEMA = {
    "source": pl.String(),
    "latitude": pl.Float64(),  # the point in the request (geometry.coordinates of the answer)
    "longitude": pl.Float64(),
    "time_standard": pl.String(),  # "LST": the day is a local-solar-time day
    "request_sources": pl.String(),  # header.sources of the whole request, e.g. "MERRA2,GEOSIT,FLASHFLUX,POWER"
    "api_version": pl.String(),  # header.api.version, for the citation
    "ingested_at": UTC_TIME,
}


def schema(parameters: list[str]) -> dict[str, pl.DataType]:
    return {"date": pl.Date(), **dict.fromkeys(parameters, pl.Float64()), **LINEAGE_SCHEMA}


def fetch(client: httpx.Client, cfg: dict[str, Any], start: date, end: date) -> httpx.Response:
    """Download the daily values of [start, end] (both inclusive)."""
    src = cfg["sources"][NAME]
    params = {
        "parameters": ",".join(src["parameters"]),
        "community": src["community"],
        "latitude": cfg["location"]["latitude"],
        "longitude": cfg["location"]["longitude"],
        "start": f"{start:%Y%m%d}",
        "end": f"{end:%Y%m%d}",
        "format": "JSON",
    }
    return get(client, src["url"], params, max_retries=cfg["providers"][src["provider"]]["max_retries"])


def to_frame(payload: dict[str, Any], cfg: dict[str, Any], ingested_at: datetime | None = None) -> pl.DataFrame:
    """Turn the JSON payload into one row per day, with the explicit schema.

    Data quality: the fill value becomes null; a day where every parameter is null is dropped (the newest days).
    A parameter missing from the answer is a null column only when the API explains it in `messages`; an
    unexplained missing parameter, an unexpected one, or an answer with no data at all fails.
    """
    parameters = cfg["sources"][NAME]["parameters"]
    header = payload["header"]
    values = payload["properties"]["parameter"]
    missing, unexpected = set(parameters) - set(values), set(values) - set(parameters)
    if unexpected or (missing and not payload.get("messages")):
        raise ValueError(f"{NAME}: parameters missing {sorted(missing)}, unexpected {sorted(unexpected)}")
    if missing:
        print(f"{NAME}: WARNING no {sorted(missing)}: {' '.join(payload['messages'])}", flush=True)

    days = sorted(next(iter(values.values())))
    fill = header["fill_value"]
    lon, lat = payload["geometry"]["coordinates"][:2]
    df = (
        pl.DataFrame(
            {
                "date": days,
                **{p: [values[p][d] if p in values else None for d in days] for p in parameters},
            },
            schema={"date": pl.String(), **dict.fromkeys(parameters, pl.Float64())},
        )
        .with_columns(pl.col("date").str.to_date("%Y%m%d"), pl.col(parameters).replace(fill, None))
        .filter(~pl.all_horizontal(pl.col(parameters).is_null()))
        .with_columns(
            source=pl.lit(NAME),
            latitude=pl.lit(lat, pl.Float64()),
            longitude=pl.lit(lon, pl.Float64()),
            time_standard=pl.lit(header["time_standard"]),
            request_sources=pl.lit(",".join(header["sources"])),
            api_version=pl.lit(header["api"]["version"]),
            ingested_at=pl.lit(ingested_at or datetime.now(UTC), UTC_TIME),
        )
    )
    if df.is_empty():
        raise ValueError(f"{NAME}: no data in {header['start']}..{header['end']} (every value is the fill value)")
    if df.schema != pl.Schema(schema(parameters)):
        raise ValueError(f"{NAME}: schema {df.schema} does not match the expected schema")
    return df


def year_range(cfg: dict[str, Any], year: int, today: date) -> tuple[date, date]:
    """The days of one year to ask for: not before start_date and not after today (the API refuses the future)."""
    first = date.fromisoformat(cfg["sources"][NAME]["start_date"])
    return max(date(year, 1, 1), first), min(date(year, 12, 31), today)


def download_years(cfg: dict[str, Any], years: list[int], today: date, pause_s: float = PAUSE_S) -> list[Path]:
    """Download whole years, one request each, and overwrite their files (idempotent). Prints progress per year."""
    src = cfg["sources"][NAME]
    paths = []
    started = time.monotonic()
    with make_client(cfg["providers"][src["provider"]]) as client:
        for i, year in enumerate(years, start=1):
            start, end = year_range(cfg, year, today)
            df = to_frame(fetch(client, cfg, start, end).json(), cfg)
            if (df["date"].dt.year() != year).any():
                raise ValueError(f"{NAME}: the answer for {year} has days of other years")
            paths.append(write_partition(df, cfg["storage"]["raw_root"], NAME, year))
            print(
                f"{NAME}: {i}/{len(years)} year={year} rows={df.height} last_day={df['date'].max()!s} "
                f"sources={df['request_sources'][0]!s} elapsed={time.monotonic() - started:.0f}s",
                flush=True,
            )
            if i < len(years):
                time.sleep(pause_s)
    return paths


def backfill(cfg: dict[str, Any], first_year: int, last_year: int) -> list[Path]:
    """Download and store every year in [first_year, last_year] (from start_date at the earliest)."""
    today = datetime.now(UTC).date()
    start_year = date.fromisoformat(cfg["sources"][NAME]["start_date"]).year
    years = list(range(max(first_year, start_year), min(last_year, today.year) + 1))
    print(f"{NAME}: backfill {years[0]}..{years[-1]} ({len(years)} years)", flush=True)
    return download_years(cfg, years, today)


def run(cfg: dict[str, Any], today: date | None = None) -> list[Path]:
    """The daily run: download again the year(s) that the last REFRESH_DAYS available days touch; overwrite them."""
    today = today or datetime.now(UTC).date()
    years = refresh_years(today, cfg["sources"][NAME]["lag_days"], REFRESH_DAYS)
    return download_years(cfg, years, today)
