-- ЦГО, the official monthly series of the Kyiv station: one row per month (1881+), with the official 1991-2020
-- normal of that month and the anomaly. Monthly charts and "normal vs official normal" only; not in any daily mean
-- (PLAN). Rows with a null month (the year mean / year sum) stay in staging.
with observed as (
    select
        year,
        month,
        max(value) filter (where variable = 'temperature_mean') as temperature_mean_c,
        max(value) filter (where variable = 'precipitation_sum') as precipitation_mm
    from {{ ref('stg_cgo') }}
    where kind = 'observed'
        and month is not null
    group by year, month
),

normals as (
    select
        month,
        max(value) filter (where variable = 'temperature_mean') as temperature_mean_c,
        max(value) filter (where variable = 'precipitation_sum') as precipitation_mm
    from {{ ref('stg_cgo') }}
    where kind = 'normal_1991_2020'
        and month is not null
    group by month
)

select
    cast(observed.year as integer) as year,
    cast(observed.month as integer) as month,
    make_date(observed.year, observed.month, 1) as month_start,
    observed.temperature_mean_c,
    observed.precipitation_mm,
    normals.temperature_mean_c as normal_temperature_mean_c,
    normals.precipitation_mm as normal_precipitation_mm,
    observed.temperature_mean_c - normals.temperature_mean_c as anomaly_temperature_mean_c,
    observed.precipitation_mm - normals.precipitation_mm as anomaly_precipitation_mm
from observed
left join normals using (month)
