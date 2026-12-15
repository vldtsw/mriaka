-- The climate of each year for the History page: its rain and snow (the second row of stripes), and the hot and ice
-- days of its summer and winter (the Seasons block).
-- Rain: the station (GHCN-Daily PRCP) in its complete years (complete_year_days), else ERA5 minus its mean offset
-- from the station over the years both are complete. The offset is computed here, not fixed (checked 2026-12-14:
-- ERA5 +24 mm a year on 61 common years 1940-2005, correlation 0.75). The station is complete 1881-2005 but 1995;
-- from 2006 it has only 43-130 days a year, mostly wet ones, so its sum would be far too low.
-- Hot days (max >= 30 °C) per summer (June-August); ice days (max < 0 °C, frost all day) per winter (December of
-- the year before to February: a winter belongs to the year of its January). Only from the station's max
-- thermometer, and null unless complete_season_share of the season's days have a max.
with station as (
    select
        year,
        month(kyiv_date) as month,
        temperature_max_c,
        precipitation_mm
    from {{ ref('mart_station_daily') }}
),

station_rain as (
    select
        year,
        sum(precipitation_mm) as precipitation_mm
    from station
    group by year
    having count(precipitation_mm) >= {{ var('complete_year_days') }}
),

era5_rain as (
    select
        year(kyiv_date) as year,
        sum(precipitation_mm) as precipitation_mm
    from {{ ref('nrm_daily_observed') }}
    where model = 'era5'
    group by year
    having count(precipitation_mm) >= {{ var('complete_year_days') }}
),

era5_offset as (
    select avg(era5_rain.precipitation_mm - station_rain.precipitation_mm) as offset_mm
    from era5_rain
    inner join station_rain using (year)
),

rain as (
    select
        year,
        precipitation_mm,
        'station' as precipitation_source
    from station_rain

    union all

    -- No offset without a common year: then ERA5 has no row (a gap, not an uncorrected sum).
    select
        era5_rain.year,
        era5_rain.precipitation_mm - era5_offset.offset_mm as precipitation_mm,
        'era5' as precipitation_source
    from era5_rain
    cross join era5_offset
    where era5_offset.offset_mm is not null
        and era5_rain.year not in (select station_rain.year from station_rain)
),

seasons as (
    select
        case when month = 12 then year + 1 else year end as season_year,
        case when month in (6, 7, 8) then 'summer' else 'winter' end as season,
        count(temperature_max_c) as days_with_max,
        count(*) filter (where temperature_max_c >= 30) as hot_days,
        count(*) filter (where temperature_max_c < 0) as ice_days
    from station
    where month in (12, 1, 2, 6, 7, 8)
    group by all
),

complete_seasons as (
    select
        season_year as year,
        max(hot_days) filter (where season = 'summer') as hot_days,
        max(ice_days) filter (where season = 'winter') as ice_days
    from seasons
    -- The days of the season: June-August 92; December-February 90, or 91 when February has 29.
    where days_with_max >= {{ var('complete_season_share') }}
        * case
            when season = 'summer' then 92
            else datediff('day', make_date(season_year - 1, 12, 1), make_date(season_year, 3, 1))
        end
    group by season_year
)

select
    coalesce(rain.year, complete_seasons.year) as year,
    rain.precipitation_mm,
    rain.precipitation_source,
    complete_seasons.hot_days,
    complete_seasons.ice_days
from rain
full outer join complete_seasons using (year)
