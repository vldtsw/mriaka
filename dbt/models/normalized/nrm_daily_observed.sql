-- The observed votes, one row per (Kyiv day, independent source), all in one shape for cns_daily_observed:
-- ERA5 (the whole ERA5 family = one vote; complete Kyiv days, 1940+), station 33345 (1881+) and NASA POWER (1981+).
-- NASA's day is local solar time and the station's is its own observation day: both used as is.
-- NASA POWER votes for rain and wind only, not for temperature: its winters are much colder than the station's
-- (1991-2020, January: mean min -9.3 vs -5.4 °C, mean max -3.0 vs -0.6 °C; July within 0.8 °C), and its newest
-- ~3 days are missing, so a winter day without NASA would look warmer than a normal with NASA.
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
    cast(null as double) as temperature_min_c,
    cast(null as double) as temperature_max_c,
    precipitation_mm,
    precipitation_mm >= {{ var('wet_day_mm') }} as is_wet_day,
    null as weather_code,
    wind_speed_ms as wind_speed_mean_ms,
    wind_direction_deg
from {{ ref('stg_nasa_power') }}
-- The newest ~3 days are still the fill value (null).
where stg_nasa_power.temperature_min_c is not null
    and stg_nasa_power.temperature_max_c is not null
