-- One row per (source, model, Kyiv day): daily values computed from that model's own hourly data (PLAN: per source
-- first, the mean across sources later). A day is complete only when every hour of it is there: Kyiv days have
-- 23 hours (spring DST), 25 hours (autumn DST) or 24 hours.
with temperature as (
    select
        source,
        model,
        kyiv_date,
        count(temperature_c) as temperature_hours,
        min(temperature_c) as temperature_min_c,
        max(temperature_c) as temperature_max_c
    from {{ ref('nrm_hourly') }}
    group by source, model, kyiv_date
),

precipitation as (
    select
        source,
        model,
        precipitation_kyiv_date as kyiv_date,
        count(precipitation_mm) as precipitation_hours,
        sum(precipitation_mm) as precipitation_mm
    from {{ ref('nrm_hourly') }}
    group by source, model, precipitation_kyiv_date
),

days as (
    select
        *,
        date_diff(
            'hour',
            cast(kyiv_date as timestamp) at time zone 'Europe/Kyiv',
            cast(kyiv_date + 1 as timestamp) at time zone 'Europe/Kyiv'
        ) as expected_hours
    from temperature
    full outer join precipitation using (source, model, kyiv_date)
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
    coalesce(temperature_hours = expected_hours and precipitation_hours = expected_hours, false) as is_complete
from days
