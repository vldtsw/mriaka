-- The normal of every calendar day (366 rows, on the leap year 2000): the mean of the observed consensus over the
-- WMO standard period 1991-2020 (dbt vars), over a window of ±7 days around the day. One calendar day has only 30
-- values (one per year), so its plain mean jumps from day to day; the 15-day window gives ~450 values and a smooth
-- curve. The window wraps over New Year (31 Dec is next to 1 Jan). 29 February needs no special rule: its window
-- has 22 Feb - 7 Mar of every year.
with observed as (
    select
        {{ calendar_day('kyiv_date') }} as calendar_day,
        dayofyear({{ calendar_day('kyiv_date') }}) as day_of_year,
        year(kyiv_date) as year,
        temperature_min_c,
        temperature_max_c,
        precipitation_mm
    from {{ ref('cns_daily_observed') }}
    where year(kyiv_date) between {{ var('normal_first_year') }} and {{ var('normal_last_year') }}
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
        observed.year,
        observed.temperature_min_c,
        observed.temperature_max_c,
        observed.precipitation_mm
    from calendar
    inner join observed
        -- Within the window, or within it across New Year (day 1 is next to day 366).
        on abs(calendar.day_of_year - observed.day_of_year) <= {{ var('normal_window_days') }}
            or abs(calendar.day_of_year - observed.day_of_year) >= 366 - {{ var('normal_window_days') }}
)

select
    calendar_day,
    month(calendar_day) as month,
    day(calendar_day) as day,
    avg(temperature_min_c) as temperature_min_c,
    avg(temperature_max_c) as temperature_max_c,
    avg(precipitation_mm) as precipitation_mm,
    count(*) as days,
    count(distinct year) as years
from in_window
group by calendar_day
