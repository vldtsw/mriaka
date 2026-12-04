-- Every hourly source in one table, with the Kyiv wall-clock time and the Kyiv day each value belongs to.
-- The only place where UTC becomes Europe/Kyiv (decision 2026-12-04); the time zone rules handle DST.
with hourly as (
    select * from {{ ref('stg_open_meteo_archive') }}
    union all
    select * from {{ ref('stg_open_meteo_forecast') }}
)

select
    source,
    model,
    time_utc,
    time_utc at time zone 'Europe/Kyiv' as time_kyiv,
    -- Instant variables (temperature, wind, ...) belong to the Kyiv day of their own time.
    cast(time_utc at time zone 'Europe/Kyiv' as date) as kyiv_date,
    -- Precipitation and snowfall are the sum of the PRECEDING hour (open-meteo.com/en/docs), so they belong to the
    -- Kyiv day in which that hour starts: the value at 00:00 Kyiv is rain of 23:00-24:00 of the day before.
    cast((time_utc - interval 1 hour) at time zone 'Europe/Kyiv' as date) as precipitation_kyiv_date,
    temperature_c,
    relative_humidity_pct,
    dew_point_c,
    apparent_temperature_c,
    precipitation_mm,
    snowfall_cm,
    pressure_msl_hpa,
    cloud_cover_pct,
    wind_speed_kmh,
    wind_direction_deg,
    weather_code,
    grid_latitude,
    grid_longitude,
    ingested_at
from hourly
