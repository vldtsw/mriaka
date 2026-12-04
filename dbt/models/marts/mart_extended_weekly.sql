-- "Months", weekly anomalies: the 45-day outlook in weeks of 7 days from its first day (week 1 = days 1-7). Only
-- full weeks: a part week at the end would compare 3 days with a 7-day normal.
with days as (
    select
        *,
        (utc_date - min(utc_date) over ()) // 7 + 1 as week
    from {{ ref('mart_extended') }}
)

select
    week,
    min(utc_date) as week_start,
    max(utc_date) as week_end,
    min(sources) as sources_min,
    avg(anomaly_temperature_min_c) as anomaly_temperature_min_c,
    avg(anomaly_temperature_max_c) as anomaly_temperature_max_c,
    sum(precipitation_mm) as precipitation_mm,
    sum(normal_precipitation_mm) as normal_precipitation_mm,
    sum(precipitation_mm) - sum(normal_precipitation_mm) as anomaly_precipitation_mm
from days
group by week
having count(*) = 7
