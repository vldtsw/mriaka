-- "On this day": one row per calendar day (366, on the leap year 2000) with the records of station 33345 (1856+)
-- and the normal. Records come from the station only (mart_station_daily), not from the consensus: a mean of 2-3
-- sources is smoother than one source, so the years with one source (1881-1939) would win records unfairly. A day
-- the station's daily series do not have takes the readings at fixed hours of 1856-1880 (nrm_daily_early_readings);
-- they can only make a record too cautious, never too extreme. Rain has no such readings: 1881+. A record
-- shared by several years belongs to the first year that set it. `first_year` .. `last_year` is the range of years
-- with a temperature (a min or a max: a station day can have one of them); `years` counts them.
with station_days as (
    select
        kyiv_date,
        calendar_day,
        year,
        temperature_min_c,
        temperature_max_c,
        precipitation_mm
    from {{ ref('mart_station_daily') }}
),

early_days as (
    select
        early.kyiv_date,
        {{ calendar_day('early.kyiv_date') }} as calendar_day,
        year(early.kyiv_date) as year,
        early.temperature_min_c,
        early.temperature_max_c
    from {{ ref('nrm_daily_early_readings') }} as early
    anti join station_days using (kyiv_date)
),

days as (
    select * from station_days
    union all by name
    select * from early_days
),

records as (
    select
        calendar_day,
        max(temperature_max_c) as record_high_c,
        first(year order by temperature_max_c desc, kyiv_date asc) as record_high_year,
        min(temperature_min_c) as record_low_c,
        first(year order by temperature_min_c asc, kyiv_date asc) as record_low_year,
        max(precipitation_mm) as record_precipitation_mm,
        first(year order by precipitation_mm desc, kyiv_date asc) as record_precipitation_year,
        min(year) filter (where temperature_min_c is not null or temperature_max_c is not null) as first_year,
        max(year) filter (where temperature_min_c is not null or temperature_max_c is not null) as last_year,
        count(*) filter (where temperature_min_c is not null or temperature_max_c is not null) as years
    from days
    group by all
)

select
    records.calendar_day,
    month(records.calendar_day) as month,
    day(records.calendar_day) as day,
    records.record_high_c,
    records.record_high_year,
    records.record_low_c,
    records.record_low_year,
    records.record_precipitation_mm,
    records.record_precipitation_year,
    records.first_year,
    records.last_year,
    records.years,
    normals.temperature_min_c as normal_temperature_min_c,
    normals.temperature_max_c as normal_temperature_max_c,
    normals.precipitation_mm as normal_precipitation_mm
from records
left join {{ ref('mart_normals') }} as normals using (calendar_day)
