-- Rain and snow of every day since 1881 as one series, for "this day in every year" on the History page: the
-- station's day in the years mart_climate_yearly takes from the station, else ERA5's day. No offset on a day: the
-- 24 mm a year of the yearly sums is 0.07 mm a day. Before ERA5 starts (1940) an incomplete station year gives its
-- days too (1884 and 1938 miss January): a year sum needs the whole year, a day does not. Not later: from 2006 the
-- station has mostly its wet days.
-- ERA5 drizzles: on the 23 660 common days of 1940-2005 it has no rain on 44 % of the days, the station on 58 %
-- (under 1 mm: 67 % and 73 %; checked 2026-12-15). So the page counts "under 1 mm", never "0 mm".
with era5_start as (
    select min(year(kyiv_date)) as year
    from {{ ref('nrm_daily_observed') }}
    where model = 'era5'
),

station_years as (
    select year
    from {{ ref('mart_climate_yearly') }}
    where precipitation_source = 'station'

    union distinct

    select year
    from {{ ref('mart_station_daily') }}
    where year < (select era5_start.year from era5_start)
),

era5_years as (
    select year
    from {{ ref('mart_climate_yearly') }}
    where precipitation_source = 'era5'
)

select
    kyiv_date,
    {{ calendar_day('kyiv_date') }} as calendar_day,
    year,
    precipitation_mm,
    'station' as source
from {{ ref('mart_station_daily') }}
where year in (select station_years.year from station_years)
    and precipitation_mm is not null

union all

select
    kyiv_date,
    {{ calendar_day('kyiv_date') }} as calendar_day,
    year(kyiv_date) as year,
    precipitation_mm,
    'era5' as source
from {{ ref('nrm_daily_observed') }}
where model = 'era5'
    and year(kyiv_date) in (select era5_years.year from era5_years)
    and precipitation_mm is not null
