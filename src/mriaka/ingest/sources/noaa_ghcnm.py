"""NOAA GHCN-Monthly v4: the monthly mean temperature of Kyiv (station 33345), 1812+ with a gap 1845-1853.

Settings: config.toml [sources.noaa_ghcnm] and its provider, [providers.noaa].
Storage: one file with the whole series, source=noaa_ghcnm/data.parquet; one row per (year, month).
Terms: NOAA asks for a citation (Menne et al. 2017, doi:10.7289/V5XW4GTH) and states no limit on the use.

What differs from the other sources:
- One tar.gz with every station of the world (46 MB), rebuilt daily; only the rows of Kyiv are kept.
- Fixed-width text (NOAA readme.txt, section DATA FORMAT): id 1-11, year 12-15, element 16-19, then 12 times a value
  (5 characters, hundredths of °C, -9999 = missing) and three flags: DM (measurement), QC (quality), DS (source).
- "qcu" is the unadjusted file; "qcf" is adjusted for breaks. The unadjusted one joins the ЦГО series at 1881
  without a step (docs/sources.md).
- The QC flag marks a value that failed a NOAA check (July 1813 = 56.8 °C, "R"). Flagged values are kept with the
  flag; dbt decides. A missing month is not stored.
"""

from __future__ import annotations

import io
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest.http import get, make_client
from mriaka.ingest.storage import write_partition

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "noaa_ghcnm"

MISSING = -9999
MONTH_WIDTH = 8  # the value (5) and its three flags
LINE_WIDTH = 19 + 12 * MONTH_WIDTH

SCHEMA = {
    "year": pl.Int16(),
    "month": pl.Int8(),
    "value": pl.Float64(),  # °C
    "dm_flag": pl.String(),
    "q_flag": pl.String(),  # quality flag: null = passed every NOAA check
    "s_flag": pl.String(),  # source flag
    "source": pl.String(),
    "station_id": pl.String(),
    "ingested_at": pl.Datetime("us", "UTC"),
}


def station_lines(content: bytes, station: str) -> list[str]:
    """The station's lines of the one .dat file in the tar.gz."""
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as tar:
        for member in tar:
            if member.name.endswith(".dat"):
                data = tar.extractfile(member)
                assert data is not None  # a .dat is a file, not a folder
                prefix = station.encode()
                return [line.decode("ascii").rstrip("\r\n") for line in data if line.startswith(prefix)]
    raise ValueError(f"{NAME}: no .dat file in the archive")


def fetch(client: httpx.Client, cfg: dict[str, Any]) -> httpx.Response:
    src = cfg["sources"][NAME]
    return get(client, src["url"], {}, max_retries=cfg["providers"][src["provider"]]["max_retries"])


def to_frame(content: bytes, cfg: dict[str, Any], ingested_at: datetime | None = None) -> pl.DataFrame:
    """Turn the station's lines into one row per (year, month) in °C, with the explicit schema.

    Data quality: a line that is too short, an element other than TAVG or a repeated (year, month) fails.
    """
    station = cfg["sources"][NAME]["station_id"]
    rows = []
    for line in station_lines(content, station):
        line = line.ljust(LINE_WIDTH)  # the last flags are blank, and an editor or a mirror can strip them
        if line[15:19] != "TAVG":
            raise ValueError(f"{NAME}: element {line[15:19]!r}, expected TAVG")
        for month in range(1, 13):
            start = 19 + (month - 1) * MONTH_WIDTH
            value = int(line[start : start + 5])
            if value != MISSING:
                flags = [flag.strip() or None for flag in line[start + 5 : start + MONTH_WIDTH]]
                rows.append((int(line[11:15]), month, value / 100, *flags))
    if not rows:
        raise ValueError(f"{NAME}: no values for station {station}")
    df = (
        pl.DataFrame(rows, schema={k: SCHEMA[k] for k in list(SCHEMA)[:6]}, orient="row")
        .with_columns(
            source=pl.lit(NAME),
            station_id=pl.lit(station),
            ingested_at=pl.lit(ingested_at or datetime.now(UTC), pl.Datetime("us", "UTC")),
        )
        .sort("year", "month")
    )
    duplicates = df.height - df.select("year", "month").n_unique()
    if duplicates:
        raise ValueError(f"{NAME}: {duplicates} rows repeat a (year, month)")
    if df.schema != pl.Schema(SCHEMA):
        raise ValueError(f"{NAME}: schema {df.schema} does not match the expected schema")
    return df


def run(cfg: dict[str, Any]) -> Path:
    """The monthly run: download the archive and overwrite the one partition (idempotent)."""
    src = cfg["sources"][NAME]
    with make_client(cfg["providers"][src["provider"]]) as client:
        resp = fetch(client, cfg)
    df = to_frame(resp.content, cfg)
    path = write_partition(df, cfg["storage"]["raw_root"], NAME)
    years = df["year"].unique().sort().to_list()
    print(
        f"{NAME}: rows={df.height} years={years[0]}..{years[-1]} flagged={df['q_flag'].count()} "
        f"bytes={len(resp.content)} last-modified={resp.headers.get('Last-Modified')} file={path}",
        flush=True,
    )
    return path
