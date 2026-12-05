-- One row per (source, model, Kyiv day): daily values computed from that model's own hourly data (per source
-- first, the mean across sources later). A day is complete only when every hour of it is there: Kyiv days have
-- 23 hours (spring DST), 25 hours (autumn DST) or 24 hours.
with instant as (
    select
        source,
        model,
        kyiv_date,
        count(temperature_c) as temperature_hours,
        min(temperature_c) as temperature_min_c,
        max(temperature_c) as temperature_max_c,
        avg(wind_speed_ms) as wind_speed_mean_ms,
        max(wind_speed_ms) as wind_speed_max_ms,
        {{ circular_mean_deg('wind_direction_deg') }} as wind_direction_deg
    from {{ ref('nrm_hourly') }}
    group by source, model, kyiv_date
),

-- Values of a period (the hour before or after `time_utc`, see nrm_hourly), on the Kyiv day where the period starts.
period as (
    select
        source,
        model,
        precipitation_kyiv_date as kyiv_date,
        count(precipitation_mm) as precipitation_hours,
        sum(precipitation_mm) as precipitation_mm,
        -- The chance of rain or snow in the day: the highest hourly chance, the same rule as Open-Meteo's own daily
        -- precipitation_probability_max. Null for a model or source without it.
        max(precipitation_probability_pct) as precipitation_probability_pct,
        -- The most severe weather of the day, the same rule as Open-Meteo's own daily weather_code
        -- (open-meteo.com/en/docs: "The most severe weather condition on a given day"): the highest WMO code.
        max(weather_code) as weather_code
    from {{ ref('nrm_hourly') }}
    group by source, model, precipitation_kyiv_date
),

days as (
    -- `*` with `using`: DuckDB gives each key column once, the non-null side of the full outer join.
    select
        *,  -- noqa: RF02
        date_diff(
            'hour',
            cast(kyiv_date as timestamp) at time zone 'Europe/Kyiv',
            cast(kyiv_date + 1 as timestamp) at time zone 'Europe/Kyiv'
        ) as expected_hours
    from instant
    full outer join period using (source, model, kyiv_date)
)

select
    source,
    model,
    kyiv_date,
    expected_hours,
    temperature_hours,
    temperature_min_c,
    temperature_max_c,
    precipitation_hours,
    precipitation_mm,
    precipitation_mm >= {{ var('wet_day_mm') }} as is_wet_day,
    precipitation_probability_pct,
    weather_code,
    wind_speed_mean_ms,
    wind_speed_max_ms,
    wind_direction_deg,
    coalesce(temperature_hours = expected_hours and precipitation_hours = expected_hours, false) as is_complete
from days
