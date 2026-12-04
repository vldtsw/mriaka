-- Every day from the first ERA5 day (1940) to the last forecast day is there. A gap means the archive is more days
-- behind than the forecast's past days cover, so a run of the ingest is missing.
-- Before 1940 the station is the only source, and GHCN-Daily has real gaps there (e.g. Jan-Feb 1916, Jan 1938:
-- 319 days in 1881-1939, checked 2026-12-04), so those years are not tested.
with bounds as (
    select
        (
            select min(kyiv_date) from {{ ref('nrm_daily_observed') }}
            where model = 'era5'
        ) as first_day,
        (select max(kyiv_date) from {{ ref('mart_daily') }}) as last_day
),

every_day as (
    select cast(days.day as date) as kyiv_date
    from bounds
    cross join range(bounds.first_day, bounds.last_day + 1, interval 1 day) as days (day)
)

select every_day.kyiv_date
from every_day
anti join {{ ref('mart_daily') }} using (kyiv_date)
