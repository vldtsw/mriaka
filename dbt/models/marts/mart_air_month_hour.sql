-- The usual fine dust of every hour of the day in every month (12 x 24 rows, Kyiv time), for the heat map of the
-- History page. Each hour of the archive counts once.
-- 2018 is left out: the model has 7-14 µg/m³ too much in every month of it (docs/sources.md «Air quality»).
with hourly as (
    select
        time_utc at time zone 'Europe/Kyiv' as time_kyiv,
        pm2_5_ugm3
    from {{ ref('stg_open_meteo_air_archive') }}
    where pm2_5_ugm3 is not null
)

select
    month(time_kyiv) as month,
    hour(time_kyiv) as hour_kyiv,
    avg(pm2_5_ugm3) as pm2_5_ugm3,
    min(year(time_kyiv)) as first_year,
    max(year(time_kyiv)) as last_year
from hourly
where year(time_kyiv) != 2018
group by all
