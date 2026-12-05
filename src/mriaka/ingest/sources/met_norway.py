"""MET Norway Locationforecast 2.0 (compact): the yr.no forecast for Kyiv, ~9 days, one more independent vote.

Settings: config.toml [sources.met_norway] and its provider, [providers.met_norway] (Terms of Service there).
Storage: one file with only the newest forecast, source=met_norway/data.parquet, one row per time step.

What differs from the Open-Meteo sources:
- Conditional requests. The terms say: never ask again before the Expires header, and send If-Modified-Since = the
  previous Last-Modified. Both headers are stored as columns of the file itself, so the state travels with the data
  in the `data` branch and needs no extra file (decision 2026-12-04).
- 304 Not Modified is a normal answer: the stored forecast is still the newest one. The same rows are written again
  with the new ingested_at and Expires, so ingested_at means "last confirmed as the newest forecast" and the
  freshness check (dbt source freshness) does not warn about a forecast that did not change.
- The step changes: hourly for ~2.5 days, then every 6 hours. Precipitation and the weather symbol are given for the
  next 1 hour and the next 6 hours, so both are kept; dbt decides how to use them.
"""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from mriaka.ingest.http import get, make_client
from mriaka.ingest.storage import read_partition, write_partition

# Module name = config section [sources.<NAME>] = partition source=<NAME>.
NAME = "met_norway"

# The compact product's instant values (units in meta.units: hPa, celsius, %, degrees, m/s).
INSTANT = [
    "air_pressure_at_sea_level",
    "air_temperature",
    "cloud_area_fraction",
    "relative_humidity",
    "wind_from_direction",
    "wind_speed",
]
# Period values: precipitation (mm) and the weather symbol of the next 1 and 6 hours.
PERIODS = {"1h": "next_1_hours", "6h": "next_6_hours"}
VALUES = [*INSTANT, *[f"{v}_{p}" for p in PERIODS for v in ("precipitation_amount", "symbol_code")]]

# The terms allow at most 4 decimals in coordinates; 5 or more give 403.
COORDINATE_DECIMALS = 4

UTC_TIME = pl.Datetime("us", "UTC")
SCHEMA = {
    "time": UTC_TIME,
    **{v: pl.String() if v.startswith("symbol_code") else pl.Float64() for v in VALUES},
    "source": pl.String(),
    "latitude": pl.Float64(),  # the point in the request (no grid snapping: MET interpolates to the point)
    "longitude": pl.Float64(),
    "api_updated_at": UTC_TIME,  # meta.updated_at: when MET made this forecast
    "last_modified": UTC_TIME,  # the Last-Modified header: sent back as If-Modified-Since
    "expires": UTC_TIME,  # the Expires header: no new request before it
    "ingested_at": UTC_TIME,
}


def point(cfg: dict[str, Any]) -> tuple[float, float]:
    """The city's coordinates, rounded to the decimals the terms allow."""
    loc = cfg["location"]
    return round(loc["latitude"], COORDINATE_DECIMALS), round(loc["longitude"], COORDINATE_DECIMALS)


def fetch(client: httpx.Client, cfg: dict[str, Any], if_modified_since: datetime | None = None) -> httpx.Response:
    """Download the forecast; with if_modified_since the answer can be 304 Not Modified (no body).

    httpx asks for gzip itself (Accept-Encoding), which the terms require.
    """
    src = cfg["sources"][NAME]
    lat, lon = point(cfg)
    headers = None
    if if_modified_since is not None:  # Polars gives ZoneInfo("UTC"); format_datetime wants datetime.UTC
        headers = {"If-Modified-Since": format_datetime(if_modified_since.astimezone(UTC), usegmt=True)}
    provider = cfg["providers"][src["provider"]]
    return get(client, src["url"], {"lat": lat, "lon": lon}, max_retries=provider["max_retries"], headers=headers)


def http_time(resp: httpx.Response, header: str) -> datetime | None:
    """An HTTP-date header (Expires, Last-Modified) as a UTC datetime; None when it is absent or invalid."""
    value = resp.headers.get(header)
    if value is None:
        return None
    try:
        return parsedate_to_datetime(value).astimezone(UTC)
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float | None:
    return None if value is None else float(value)


def to_frame(payload: dict[str, Any], cfg: dict[str, Any], resp: httpx.Response, ingested_at: datetime) -> pl.DataFrame:
    """Turn the GeoJSON payload into one row per time step, with the explicit schema.

    Data quality: every instant variable must be in meta.units (a missing one fails, so the old file stays);
    a new variable that MET adds is reported and not stored. A time step without any value is dropped.
    """
    meta = payload["properties"]["meta"]
    missing = set(INSTANT) - set(meta["units"])
    if missing:
        raise ValueError(f"{NAME}: the answer has no {sorted(missing)} (meta.units: {sorted(meta['units'])})")
    extra = set(meta["units"]) - set(INSTANT) - {"precipitation_amount"}
    if extra:
        print(f"{NAME}: WARNING new variables not stored: {sorted(extra)}", flush=True)

    lat, lon = point(cfg)
    rows = []
    for step in payload["properties"]["timeseries"]:
        data = step["data"]
        details = data["instant"]["details"]
        row = {"time": datetime.fromisoformat(step["time"]), **{v: _float(details.get(v)) for v in INSTANT}}
        for suffix, key in PERIODS.items():
            period = data.get(key, {})
            row[f"precipitation_amount_{suffix}"] = _float(period.get("details", {}).get("precipitation_amount"))
            row[f"symbol_code_{suffix}"] = period.get("summary", {}).get("symbol_code")
        rows.append(row)

    df = (
        pl.DataFrame(rows, schema={c: SCHEMA[c] for c in ["time", *VALUES]})
        .filter(~pl.all_horizontal(pl.col(VALUES).is_null()))
        .with_columns(
            source=pl.lit(NAME),
            latitude=pl.lit(lat, pl.Float64()),
            longitude=pl.lit(lon, pl.Float64()),
            api_updated_at=pl.lit(datetime.fromisoformat(meta["updated_at"]), UTC_TIME),
            last_modified=pl.lit(http_time(resp, "Last-Modified"), UTC_TIME),
            expires=pl.lit(http_time(resp, "Expires"), UTC_TIME),
            ingested_at=pl.lit(ingested_at, UTC_TIME),
        )
    )
    if df.is_empty():
        raise ValueError(f"{NAME}: no data in the answer (no time step has a value)")
    if df.schema != pl.Schema(SCHEMA):
        raise ValueError(f"{NAME}: schema {df.schema} does not match the expected schema")
    return df


def run(cfg: dict[str, Any], now: datetime | None = None) -> Path | None:
    """Every run: ask only after Expires, with If-Modified-Since; overwrite the one file (idempotent).

    Returns the written path, or None when the stored forecast has not expired yet (nothing is asked; a success).
    """
    now = now or datetime.now(UTC)
    src = cfg["sources"][NAME]
    raw_root = cfg["storage"]["raw_root"]
    old = read_partition(raw_root, NAME)
    if old is not None and old["expires"][0] is not None and now < old["expires"][0]:
        print(f"{NAME}: not asked, the stored forecast expires at {old['expires'][0]}", flush=True)
        return None

    since = old["last_modified"][0] if old is not None else None
    with make_client(cfg["providers"][src["provider"]]) as client:
        resp = fetch(client, cfg, since)
    if resp.status_code == httpx.codes.NOT_MODIFIED and old is not None:
        df = old.with_columns(expires=pl.lit(http_time(resp, "Expires"), UTC_TIME), ingested_at=pl.lit(now, UTC_TIME))
        status = "304 not modified"
    else:
        df = to_frame(resp.json(), cfg, resp, now)
        status = "200 new forecast"
    path = write_partition(df, raw_root, NAME)
    row = df.row(0, named=True)
    print(
        f"{NAME}: {status}, updated_at={row['api_updated_at']} rows={df.height} "
        f"hours={df['time'].min()!s}..{df['time'].max()!s} expires={row['expires']} file={path}",
        flush=True,
    )
    return path
