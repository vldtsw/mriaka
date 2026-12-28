-- The weather now, one row: the equal mean of up to 8 "now" values, the same 8 models as the hourly consensus.
-- Votes:
-- - Open-Meteo `current=` (best_match, a 15-minute step). best_match is ICON (docs/sources.md «More votes for "now"»),
--   so this is the ICON vote, and icon_seamless is not taken again from the hourly forecast.
-- - The 6 other Open-Meteo Forecast models and MET Norway, each at the time of `current=`: on a straight line between
--   the hour before and the hour after (macro interpolate), as Open-Meteo makes its own 15-minute values. The weather
--   code is a category, so it is the model's code for the hour that contains now.
-- A model without the hour (MET Norway's file can start later) has no vote; `sources` counts the votes.
-- Only Open-Meteo has "feels like" (apparent temperature) and day / night; the UV index has one source too (GFS, via
-- `current=`), so it is not a mean. The air quality index has one source as well, the CAMS model.
with current_weather as (
    select * from {{ ref('stg_open_meteo_current') }}
),

-- The air quality is a second request, which can fail alone: a value more than 3 hours older than the weather is not
-- "now", so it is dropped (the page then shows "–").
air as (
    select air_current.european_aqi
    from {{ ref('stg_open_meteo_air_current') }} as air_current
    inner join current_weather on air_current.time_utc >= current_weather.time_utc - interval 3 hour
),

-- The hour that contains the current weather, and how far into it `current=` is (0 at :00, 0.25 at :15).
now_hour as (
    select
        date_trunc('hour', time_utc) as time_utc,
        (epoch(time_utc) - epoch(date_trunc('hour', time_utc))) / 3600.0 as weight
    from current_weather
),

model_hours as (
    select hourly.*
    from {{ ref('nrm_hourly') }} as hourly
    cross join now_hour
    where
        hourly.source in ('open_meteo_forecast', 'met_norway')
        and hourly.model != 'icon_seamless'
        and (
            hourly.time_utc in (now_hour.time_utc, now_hour.time_utc + interval 1 hour)
            -- The code of the hour that contains now: Open-Meteo stores it at the end of the hour, MET Norway at
            -- its start (nrm_hourly), so it is found by the start of the hour.
            or hourly.precipitation_start_utc = now_hour.time_utc
        )
),

model_votes as (
    select
        hour_before.model,
        {{ interpolate('hour_before.temperature_c', 'hour_after.temperature_c', 'weight') }}
            as temperature_c,
        {{ interpolate('hour_before.relative_humidity_pct', 'hour_after.relative_humidity_pct', 'weight') }}
            as relative_humidity_pct,
        {{ interpolate('hour_before.pressure_msl_hpa', 'hour_after.pressure_msl_hpa', 'weight') }}
            as pressure_msl_hpa,
        {{ interpolate('hour_before.cloud_cover_pct', 'hour_after.cloud_cover_pct', 'weight') }}
            as cloud_cover_pct,
        {{ interpolate('hour_before.wind_speed_ms', 'hour_after.wind_speed_ms', 'weight') }}
            as wind_speed_ms,
        {{ interpolate_deg('hour_before.wind_direction_deg', 'hour_after.wind_direction_deg', 'weight') }}
            as wind_direction_deg,
        this_hour.weather_code
    from model_hours as hour_before
    cross join now_hour
    left join model_hours as hour_after
        on
            hour_before.model = hour_after.model
            and now_hour.time_utc + interval 1 hour = hour_after.time_utc
    left join model_hours as this_hour
        on
            hour_before.model = this_hour.model
            and now_hour.time_utc = this_hour.precipitation_start_utc
    where hour_before.time_utc = now_hour.time_utc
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

    select * from model_votes
),

-- A category, as in the hourly consensus: the most common code; a tie goes to the more severe (higher) code.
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
        count(temperature_c) as sources,
        string_agg(model, ',' order by model) filter (where temperature_c is not null) as source_names,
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
    mean.pressure_msl_hpa,
    pressure_change.pressure_change_3h_hpa,
    mean.cloud_cover_pct,
    mean.wind_speed_ms,
    mean.wind_direction_deg,
    current_weather.uv_index,
    air.european_aqi,
    most_common_code.weather_code,
    mean.sources,
    mean.source_names,
    current_weather.ingested_at
from current_weather
cross join mean
cross join pressure_change
left join air on true
-- No code at all (no vote with one) keeps the row: a null code, not a missing "now".
left join most_common_code on true
