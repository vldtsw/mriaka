-- The lowest and the highest reading of each Kyiv day of 1856-1880, before the station's max / min thermometers
-- (1881+). Only for the records of mart_on_this_day, never for a mean or for "today among the years": readings at 3-4
-- fixed hours miss the real extremes (on ERA5 the min is 0.2-0.7 °C too high, the max 0.4-1.7 °C too low), so a record
-- from them can only be too cautious. Checks and numbers: docs/sources.md «ClimUAsd-stn.v2».
-- Digitising errors:
-- - a reading more than 15 °C above or below both the one before and the one after it (within 30 hours) is left out:
--   one reading, 1871-04-10 13:00 = -12.5 between 5.1 and 7.5, a lost sign. The next largest such jump is 13.4 °C, a
--   normal cold morning;
-- - 1858-04-23 is left out: 0.1, -3.1, 4.0, -3.1 in one day, and no neighbour station was as cold.
with neighbours as (
    select
        kyiv_date,
        temperature_c,
        temperature_c - lag(temperature_c) over readings as from_previous,
        temperature_c - lead(temperature_c) over readings as from_next,
        lead(time_utc) over readings - lag(time_utc) over readings as gap
    from {{ ref('stg_uhmi_climuasd') }}
    window readings as (order by time_utc)
)

select
    kyiv_date,
    min(temperature_c) as temperature_min_c,
    max(temperature_c) as temperature_max_c
from neighbours
where
    kyiv_date != date '1858-04-23'
    and not coalesce(
        gap <= interval 30 hours
        and (least(from_previous, from_next) > 15 or greatest(from_previous, from_next) < -15),
        false
    )
group by kyiv_date
