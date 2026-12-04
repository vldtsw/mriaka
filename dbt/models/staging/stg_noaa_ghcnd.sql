-- One row per (day, element) of station 33345 in NOAA GHCN-Daily, 1881 .. 2025-08 (no newer data). Values are
-- converted from tenths at ingest: TMAX / TMIN / TAVG in °C, PRCP in mm, SNWD in mm. The day is the station's own
-- observation day; it is close to the Kyiv day (TMIN fits a day that ends at 21:00 UTC best, checked 2026-12-04).
select
    source,
    station_id,
    date,
    element,
    value,
    unit,
    m_flag,
    q_flag,
    s_flag,
    -- readme.txt (v3.35): "Blank = did not fail any quality assurance check"; every letter is a failed check.
    q_flag is null as passed_qc,
    ingested_at
from {{ source('raw', 'noaa_ghcnd') }}
