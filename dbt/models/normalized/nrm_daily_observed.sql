-- The observed votes, one row per (Kyiv day, independent source), all in one shape for cns_daily_observed:
-- ERA5 (the whole ERA5 family = one vote; complete Kyiv days, 1940+), station 33345 (1881+) and NASA POWER (1981+).
-- NASA's day is local solar time and the station's is its own observation day: both used as is (PLAN).
select
    kyiv_date,
    source,
    model,
    temperature_min_c,
    temperature_max_c,
    precipitation_mm,
    is_wet_day,
    weather_code,
    wind_speed_mean_ms,
    wind_direction_deg
from {{ ref('nrm_daily_by_model') }}
where is_complete
    and source = 'open_meteo_archive'

union all

select
    kyiv_date,
    coalesce(temperature_series, 'noaa_ghcnd') as source,
    'station_33345' as model,
    temperature_min_c,
    temperature_max_c,
    precipitation_mm,
    precipitation_mm >= {{ var('wet_day_mm') }} as is_wet_day,
    null as weather_code,
    null as wind_speed_mean_ms,
    null as wind_direction_deg
from {{ ref('nrm_daily_station') }}

union all

select
    local_solar_date as kyiv_date,
    source,
    'nasa_power' as model,
    temperature_min_c,
    temperature_max_c,
    precipitation_mm,
    precipitation_mm >= {{ var('wet_day_mm') }} as is_wet_day,
    null as weather_code,
    wind_speed_ms as wind_speed_mean_ms,
    wind_direction_deg
from {{ ref('stg_nasa_power') }}
-- The newest ~3 days are still the fill value (null).
where temperature_min_c is not null
    and temperature_max_c is not null
