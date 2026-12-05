-- The forecast hour by hour: the consensus of every forecast model that has a value for the hour.
-- Votes: the 7 Open-Meteo Forecast models + MET Norway, equal weight (as cns_daily_forecast). The hours include the
-- forecast's past days, so the page can compare now with 3 hours ago (pressure).
-- Two kinds of values, grouped in two ways:
-- - instant values (temperature, wind, pressure, ...) by their own time;
-- - rain, snow and the weather code describe one hour, and the sources store it differently: Open-Meteo at the end
--   of the hour, MET Norway at its start. They are grouped by `precipitation_start_utc`, the hour in which the rain
--   starts, so the row of 18:00 has the rain from 18:00 to 19:00 of every source.
with votes as (
    select *
    from {{ ref('nrm_hourly') }}
    where source in ('open_meteo_forecast', 'met_norway')
),

instant as (
    select
        time_utc,
        count(temperature_c) as sources,
        string_agg(model, ',' order by model) filter (where temperature_c is not null) as source_names,
        avg(temperature_c) as temperature_c,
        min(temperature_c) as temperature_c_low,
        max(temperature_c) as temperature_c_high,
        avg(apparent_temperature_c) as apparent_temperature_c,
        avg(relative_humidity_pct) as relative_humidity_pct,
        avg(dew_point_c) as dew_point_c,
        avg(pressure_msl_hpa) as pressure_msl_hpa,
        avg(cloud_cover_pct) as cloud_cover_pct,
        avg(wind_speed_ms) as wind_speed_ms,
        {{ circular_mean_deg('wind_direction_deg') }} as wind_direction_deg
    from votes
    group by time_utc
    -- A model past its horizon has nulls; an hour that no model has any more is not a forecast hour.
    having count(temperature_c) > 0
),

hour_votes as (
    select
        precipitation_start_utc as hour_start_utc,
        model,
        precipitation_mm,
        precipitation_probability_pct,
        snowfall_cm,
        weather_code
    from votes
    where precipitation_mm is not null or weather_code is not null
),

-- The weather code is a category: the most common code of the hour; a tie goes to the more severe (higher) code.
most_common_code as (
    select
        hour_start_utc,
        weather_code
    from hour_votes
    where weather_code is not null
    group by hour_start_utc, weather_code
    qualify row_number() over (partition by hour_start_utc order by count(*) desc, weather_code desc) = 1
),

hours as (
    select
        hour_votes.hour_start_utc,
        avg(hour_votes.precipitation_mm) as precipitation_mm,
        min(hour_votes.precipitation_mm) as precipitation_mm_low,
        max(hour_votes.precipitation_mm) as precipitation_mm_high,
        count(hour_votes.precipitation_mm) as precipitation_sources,
        count(*) filter (where hour_votes.precipitation_mm >= {{ var('wet_hour_mm') }}) as wet_sources,
        -- The equal mean of the models that have the chance (not jma_seamless, not MET Norway), as in a day.
        avg(hour_votes.precipitation_probability_pct) as precipitation_probability_pct,
        avg(hour_votes.snowfall_cm) as snowfall_cm,
        any_value(most_common_code.weather_code) as weather_code
    from hour_votes
    left join most_common_code using (hour_start_utc)
    group by hour_votes.hour_start_utc
)

select
    instant.time_utc,
    instant.time_utc at time zone 'Europe/Kyiv' as time_kyiv,
    instant.sources,
    instant.source_names,
    instant.temperature_c,
    instant.temperature_c_low,
    instant.temperature_c_high,
    instant.apparent_temperature_c,
    instant.relative_humidity_pct,
    instant.dew_point_c,
    instant.pressure_msl_hpa,
    instant.cloud_cover_pct,
    instant.wind_speed_ms,
    instant.wind_direction_deg,
    hours.precipitation_mm,
    hours.precipitation_mm_low,
    hours.precipitation_mm_high,
    hours.precipitation_sources,
    hours.wet_sources,
    hours.precipitation_probability_pct,
    hours.snowfall_cm,
    hours.weather_code
from instant
left join hours on instant.time_utc = hours.hour_start_utc
