-- The weather now, one row: the equal mean of two independent "now" values.
-- Votes: Open-Meteo `current=` (best_match, a 15-minute step) and MET Norway's hour that contains it (its first
-- forecast hour). MET Norway is missing when its file has no such hour; then `sources` = 1.
-- Only Open-Meteo has "feels like" (apparent temperature) and day / night. The dew point is computed from the mean
-- temperature and humidity, so the three numbers on the page agree.
with current_weather as (
    select * from {{ ref('stg_open_meteo_current') }}
),

-- The hour that contains the current weather: MET Norway's vote and the pressure tendency are read at this hour.
now_hour as (
    select date_trunc('hour', time_utc) as time_utc
    from current_weather
),

votes as (
    select
        'open_meteo_current' as model,
        temperature_c,
        relative_humidity_pct,
        pressure_msl_hpa,
        cloud_cover_pct,
        wind_speed_kmh / 3.6 as wind_speed_ms,
        wind_direction_deg,
        weather_code
    from current_weather

    union all

    select
        hourly.model,
        hourly.temperature_c,
        hourly.relative_humidity_pct,
        hourly.pressure_msl_hpa,
        hourly.cloud_cover_pct,
        hourly.wind_speed_ms,
        hourly.wind_direction_deg,
        hourly.weather_code
    from {{ ref('nrm_hourly') }} as hourly
    inner join now_hour on hourly.time_utc = now_hour.time_utc
    where hourly.source = 'met_norway'
),

-- A category, as in the daily consensus: the most common code; with two votes a tie goes to the more severe code.
most_common_code as (
    select weather_code
    from votes
    where weather_code is not null
    group by weather_code
    order by count(*) desc, weather_code desc
    limit 1
),

-- The pressure tendency: the hourly consensus at the hour of now minus 3 hours before (same models, same method).
pressure_change as (
    select
        max(hourly.pressure_msl_hpa) filter (where hourly.time_utc = now_hour.time_utc)
        - max(hourly.pressure_msl_hpa) filter (where hourly.time_utc = now_hour.time_utc - interval 3 hour)
            as pressure_change_3h_hpa
    from {{ ref('cns_hourly_forecast') }} as hourly
    cross join now_hour
),

mean as (
    select
        count(*) as sources,
        string_agg(model, ',' order by model) as source_names,
        avg(temperature_c) as temperature_c,
        avg(relative_humidity_pct) as relative_humidity_pct,
        avg(pressure_msl_hpa) as pressure_msl_hpa,
        avg(cloud_cover_pct) as cloud_cover_pct,
        avg(wind_speed_ms) as wind_speed_ms,
        {{ circular_mean_deg('wind_direction_deg') }} as wind_direction_deg
    from votes
)

select
    current_weather.time_utc,
    current_weather.time_utc at time zone 'Europe/Kyiv' as time_kyiv,
    current_weather.is_day,
    mean.temperature_c,
    current_weather.apparent_temperature_c,
    mean.relative_humidity_pct,
    {{ dew_point_c('mean.temperature_c', 'mean.relative_humidity_pct') }} as dew_point_c,
    mean.pressure_msl_hpa,
    pressure_change.pressure_change_3h_hpa,
    mean.cloud_cover_pct,
    mean.wind_speed_ms,
    mean.wind_direction_deg,
    most_common_code.weather_code,
    mean.sources,
    mean.source_names,
    current_weather.ingested_at
from current_weather
cross join mean
cross join pressure_change
-- No code at all (both votes without one) keeps the row: a null code, not a missing "now".
left join most_common_code on true
