-- The forecast hour by hour (the forecast consensus), for the "next hours" on the Now page.
-- Temperatures in °C, rain in mm (the hour that starts at `time_utc`), wind in m/s; `_low` / `_high` = the spread.
select
    time_utc,
    time_kyiv,
    temperature_c,
    temperature_c_low,
    temperature_c_high,
    apparent_temperature_c,
    relative_humidity_pct,
    dew_point_c,
    pressure_msl_hpa,
    cloud_cover_pct,
    wind_speed_ms,
    wind_direction_deg,
    precipitation_mm,
    precipitation_mm_low,
    precipitation_mm_high,
    precipitation_sources,
    wet_sources,
    precipitation_probability_pct,
    snowfall_cm,
    weather_code,
    sources,
    source_names
from {{ ref('cns_hourly_forecast') }}
