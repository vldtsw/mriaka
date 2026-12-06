-- "This day in every year" for the History trend chart: for each calendar day (366, on the leap year 2000) and each
-- year, the mean temperature of station 33345 over the window of ±normal_window_days days around the day.
-- One day alone is too noisy for a trend (5 December, 1881-2024: the years spread 4.65 °C around the trend line;
-- the 15-day window: 3.32 °C). The station alone, not the consensus: the station is 0.5-0.8 °C warmer than ERA5
-- (1940-2024), so a mean that adds ERA5 in 1940 would put a false cold step into the trend.
-- The mean of the window is the middle of the mean min and the mean max, each over the days that have it
-- (decision 2026-12-06): since 2022 NOAA often misses the 12 UTC report, so a day has the min only, and a rule of
-- "both on the same day" dropped the recent years (5 December 2025: 14 days with the min, 9 with the max).
-- On complete years 1991-2021 with the real gaps of 2022-2026 put on them, this gives a mean error of -0.01 °C.
-- A year counts only with at least this_day_min_days days with the min and this_day_min_max_days days with the
-- max in its window; a year with fewer has no row (a gap on the chart, not a zero).
-- The window wraps over New Year: the window of 31 December 2000 takes 1-7 January 2001, and that of 1 January 2001
-- takes 25-31 December 2000, so each window belongs to the year of its own calendar day.
with station as (
    select
        year,
        dayofyear(calendar_day) as day_of_year,
        temperature_min_c,
        temperature_max_c
    from {{ ref('mart_station_daily') }}
    where temperature_min_c is not null or temperature_max_c is not null
),

calendar as (
    select
        cast(range as date) as calendar_day,
        dayofyear(range) as day_of_year
    from range(date '2000-01-01', date '2001-01-01', interval 1 day)
),

in_window as (
    select
        calendar.calendar_day,
        station.temperature_min_c,
        station.temperature_max_c,
        -- A late-December day in the window of an early-January day belongs to the next year's window, and the
        -- other way round.
        station.year + case
            when station.day_of_year - calendar.day_of_year > 183 then 1
            when station.day_of_year - calendar.day_of_year < -183 then -1
            else 0
        end as year
    from calendar
    inner join station
        -- Within the window, or within it across New Year (day 1 is next to day 366), as in mart_normals.
        on abs(calendar.day_of_year - station.day_of_year) <= {{ var('normal_window_days') }}
            or abs(calendar.day_of_year - station.day_of_year) >= 366 - {{ var('normal_window_days') }}
)

select
    calendar_day,
    month(calendar_day) as month,
    day(calendar_day) as day,
    year,
    (avg(temperature_min_c) + avg(temperature_max_c)) / 2 as temperature_mean_c,
    count(temperature_min_c) as min_days,
    count(temperature_max_c) as max_days
from in_window
group by calendar_day, year
having count(temperature_min_c) >= {{ var('this_day_min_days') }}
    and count(temperature_max_c) >= {{ var('this_day_min_max_days') }}
