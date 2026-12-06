-- One row: the current weather (best_match), the 15-minute step that starts at time_utc.
select
    source,
    model,
    time as time_utc,
    interval_s,
    temperature_2m as temperature_c,
    relative_humidity_2m as relative_humidity_pct,
    apparent_temperature as apparent_temperature_c,
    is_day = 1 as is_day,
    precipitation as precipitation_mm,
    snowfall as snowfall_cm,
    weather_code,
    cloud_cover as cloud_cover_pct,
    pressure_msl as pressure_msl_hpa,
    wind_speed_10m as wind_speed_kmh,
    wind_direction_10m as wind_direction_deg,
    uv_index,
    grid_latitude,
    grid_longitude,
    ingested_at
from {{ source('raw', 'open_meteo_current') }}
