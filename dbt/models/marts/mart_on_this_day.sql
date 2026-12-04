-- "On this day": one row per calendar day (366, on the leap year 2000) with the records of station 33345 (1881+)
-- and the normal. Records come from the station only, not from the consensus: a mean of 2-3 sources is smoother
-- than one source, so the years with one source (1881-1939) would win records unfairly. A record shared by several
-- years belongs to the first year that set it. The values of every single year are in mart_history_daily.
with records as (
    select
        {{ calendar_day('kyiv_date') }} as calendar_day,
        max(temperature_max_c) as record_high_c,
        first(year(kyiv_date) order by temperature_max_c desc, kyiv_date asc) as record_high_year,
        min(temperature_min_c) as record_low_c,
        first(year(kyiv_date) order by temperature_min_c asc, kyiv_date asc) as record_low_year,
        max(precipitation_mm) as record_precipitation_mm,
        first(year(kyiv_date) order by precipitation_mm desc, kyiv_date asc) as record_precipitation_year,
        min(year(kyiv_date)) filter (where temperature_max_c is not null) as first_year,
        count(temperature_max_c) as years
    from {{ ref('nrm_daily_station') }}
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
    records.years,
    normals.temperature_min_c as normal_temperature_min_c,
    normals.temperature_max_c as normal_temperature_max_c,
    normals.precipitation_mm as normal_precipitation_mm
from records
left join {{ ref('mart_normals') }} as normals using (calendar_day)
