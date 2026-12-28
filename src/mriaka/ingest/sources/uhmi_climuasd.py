"""ClimUAsd-stn.v2 (Ukrainian Hydrometeorological Institute): the readings of the Kyiv station, 1856-1880.

Settings: config.toml [sources.uhmi_climuasd] and its provider, [providers.uhmi].
Storage: one file, source=uhmi_climuasd/data.parquet; one row per reading (3 or 4 a day).
Cite: doi.org/10.15407/uhmi.report.04.2025 (the data) and doi.org/10.1002/gdj3.70050 (the paper).

What differs from the other sources:
- One zip (23 MB) with 12 stations from 1808 to 1880; a finished, digitised archive that does not grow.
- SEF text files (Station Exchange Format 1.0.0): 12 header lines "key<tab>value", then a table with the UTC time,
  the value in °C and a `Meta` cell "orig=-5.5R|orig.time=7:00AM|orig.date=1856-01-01" (R = Réaumur, C = Celsius).
- Only the files named in config.toml are kept, 1856-1880. The older readings of Kyiv are left out: the dates of
  1812-1825 are 12 days late in the file, and the quality of 1837-1841 is not checked (docs/sources.md).
- Readings at fixed hours, not the day's real max and min. Suspicious values are kept; dbt decides.
"""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest.http import get, make_client
from mriaka.ingest.storage import write_partition

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "uhmi_climuasd"

COLUMNS = ["Year", "Month", "Day", "Hour", "Minute", "Period", "Value", "Meta"]
# What the header of a file must say, else the values are not what this module stores.
HEADER = {"SEF": "1.0.0", "ID": "Kyiv", "Vbl": "ta", "Stat": "point", "Units": "C"}

SCHEMA = {
    "time_utc": pl.Datetime("us", "UTC"),
    "value": pl.Float64(),  # °C
    "orig_value": pl.String(),  # as written in the journal: "-5.5R" (Réaumur), "-16.2C"
    "orig_time": pl.String(),  # the local hour of the reading: "7:00AM"
    "orig_date": pl.Date(),  # the local day of the reading
    "source": pl.String(),
    "station_id": pl.String(),
    "ingested_at": pl.Datetime("us", "UTC"),
}

Row = tuple[datetime, float, str, str, datetime]


def fetch(client: httpx.Client, cfg: dict[str, Any]) -> httpx.Response:
    src = cfg["sources"][NAME]
    return get(client, src["url"], {}, max_retries=cfg["providers"][src["provider"]]["max_retries"])


def read_sef(text: str, name: str) -> list[Row]:
    """The readings of one SEF file; a reading without a value is left out."""
    lines = text.splitlines()
    table = next((i for i, line in enumerate(lines) if line.split("\t") == COLUMNS), None)
    if table is None:
        raise ValueError(f"{NAME}: {name} has no table {COLUMNS}")
    header = dict(line.partition("\t")[::2] for line in lines[:table])
    wrong = {key: header.get(key) for key, value in HEADER.items() if header.get(key) != value}
    if wrong:
        raise ValueError(f"{NAME}: {name} has the header {wrong}, expected {HEADER}")
    rows = []
    for line in lines[table + 1 :]:
        year, month, day, hour, minute, _, value, meta = line.split("\t")
        if value == "NA":
            continue
        orig = dict(part.partition("=")[::2] for part in meta.split("|"))
        time_utc = datetime(int(year), int(month), int(day), int(hour), int(minute), tzinfo=UTC)
        orig_date = datetime.strptime(orig["orig.date"], "%Y-%m-%d")
        rows.append((time_utc, float(value), orig["orig"], orig["orig.time"], orig_date))
    return rows


def to_frame(content: bytes, cfg: dict[str, Any], ingested_at: datetime | None = None) -> pl.DataFrame:
    """Turn the zip into one row per reading, with the explicit schema. A missing file or a repeated time fails."""
    rows: list[Row] = []
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        members = {Path(name).name: name for name in archive.namelist()}
        for name in cfg["sources"][NAME]["files"]:
            if name not in members:
                raise ValueError(f"{NAME}: {name} is not in the archive")
            rows += read_sef(archive.read(members[name]).decode("utf-8"), name)
    df = (
        pl.DataFrame(
            [(*row[:4], row[4].date()) for row in rows],
            schema={k: SCHEMA[k] for k in list(SCHEMA)[:5]},
            orient="row",
        )
        .with_columns(
            source=pl.lit(NAME),
            station_id=pl.lit("Kyiv"),
            ingested_at=pl.lit(ingested_at or datetime.now(UTC), pl.Datetime("us", "UTC")),
        )
        .sort("time_utc")
    )
    duplicates = df.height - df["time_utc"].n_unique()
    if duplicates:
        raise ValueError(f"{NAME}: {duplicates} readings repeat a time")
    if df.is_empty():
        raise ValueError(f"{NAME}: no readings")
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
    print(
        f"{NAME}: rows={df.height} dates={df['orig_date'].min()!s}..{df['orig_date'].max()!s} "
        f"bytes={len(resp.content)} file={path}",
        flush=True,
    )
    return path
