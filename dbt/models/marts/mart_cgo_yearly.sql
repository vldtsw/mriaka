-- ЦГО, the official year means of the Kyiv station (1881+) with the official 1991-2020 normal of the year and the
-- anomaly: the trend sentence of the History page and, with older years before it, the warming stripes and the trend
-- chart (mart_stripes_yearly).
-- One homogeneous series from one station, so a year never changes because a source starts (the daily consensus gets
-- ERA5 from 1940). ЦГО publishes no year value for a year that misses a month (1981 and 1991, checked 2026-12-04):
-- such a year has no row, and the page shows a gap.
with observed as (
    select
        cast(year as integer) as year,
        max(value) filter (where variable = 'temperature_mean') as temperature_mean_c
    from {{ ref('stg_cgo') }}
    where kind = 'observed'
        and month is null
    group by year
),

normal as (
    select max(value) filter (where variable = 'temperature_mean') as temperature_mean_c
    from {{ ref('stg_cgo') }}
    where kind = 'normal_1991_2020'
        and month is null
)

select
    observed.year,
    observed.temperature_mean_c,
    normal.temperature_mean_c as normal_temperature_mean_c,
    observed.temperature_mean_c - normal.temperature_mean_c as anomaly_temperature_mean_c
from observed
cross join normal
where observed.temperature_mean_c is not null
