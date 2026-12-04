-- One row per day of NASA POWER (MERRA-2, GEOS-IT for the newest month) at (50.45, 30.52), 1981+.
-- Daily values only. The day is NASA's: `time_standard` = LST, local solar time (≈ UTC+2:02 at 30.52° E), so it is
-- close to, but not exactly, the Kyiv day; used as is (PLAN). Units from the answer's `parameters`: °C, mm/day, %,
-- m/s, degrees, kPa, kWh/m²/day. The fill value -999 is null already (ingest).
select
    source,
    date as local_solar_date,
    t2m_min as temperature_min_c,
    t2m_max as temperature_max_c,
    t2m as temperature_mean_c,
    prectotcorr as precipitation_mm,
    rh2m as relative_humidity_pct,
    ws10m as wind_speed_ms,
    wd10m as wind_direction_deg,
    ps as surface_pressure_kpa,
    allsky_sfc_sw_dwn as shortwave_radiation_kwh_m2,
    latitude,
    longitude,
    time_standard,
    request_sources,
    api_version,
    ingested_at
from {{ source('raw', 'nasa_power') }}
