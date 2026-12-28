-- The warming stripes of the History page: the mean temperature of each year and its difference from the official
-- 1991-2020 normal. ЦГО's year means (mart_cgo_yearly, 1881+); before its first year the mean of the 12 months of NOAA
-- GHCN-Monthly, the same station: in 1881-1884 the two differ by 0.01 °C on average, so the series join without a
-- correction (docs/sources.md «GHCNm v4»). Only years with 12 good months: 1814-1844 and 1854-1880; 1812 misses
-- January, July 1813 failed NOAA's check, 1845-1853 are a gap. The trend chart shows these years too; its
-- sentence is fitted on ЦГО alone (mart_cgo_yearly).
-- A later year with 11 ЦГО months has no year mean there (1981 misses January, 1991 April): NOAA's month fills it, plus
-- the mean difference of the two series over the other 11 months. Tested on the 370 months both have in 1970-2000, one
-- left out at a time: the year mean is wrong by 0.013 °C on average, 0.045 at most (2026-12-28).
with cgo as (
    select
        year,
        temperature_mean_c,
        normal_temperature_mean_c,
        'cgo' as source
    from {{ ref('mart_cgo_yearly') }}
),

official as (
    select
        min(year) as first_year,
        max(normal_temperature_mean_c) as normal_temperature_mean_c
    from cgo
),

ghcnm as (
    select
        cast(months.year as integer) as year,
        avg(months.value) as temperature_mean_c,
        max(official.normal_temperature_mean_c) as normal_temperature_mean_c,
        'noaa_ghcnm' as source
    from {{ ref('stg_noaa_ghcnm') }} as months
    cross join official
    where months.passed_qc
        and months.year < official.first_year
    group by months.year
    having count(*) = 12
),

cgo_gap_years as (
    select
        noaa.year,
        (
            sum(coalesce(months.temperature_mean_c, noaa.value))
            + avg(months.temperature_mean_c - noaa.value)
        ) / 12 as temperature_mean_c
    from {{ ref('stg_noaa_ghcnm') }} as noaa
    left join {{ ref('mart_cgo_monthly') }} as months using (year, month)
    where noaa.passed_qc
        and noaa.year not in (select cgo.year from cgo)
        -- Not the current year: its last month is only not there yet.
        and noaa.year < (select max(cgo.year) from cgo)
    group by noaa.year
    having count(*) = 12
        and count(months.temperature_mean_c) = 11
),

filled as (
    select
        cast(cgo_gap_years.year as integer) as year,
        cgo_gap_years.temperature_mean_c,
        official.normal_temperature_mean_c,
        'cgo_noaa_ghcnm' as source
    from cgo_gap_years
    cross join official
),

years as (
    select * from ghcnm
    union all by name
    select * from cgo
    union all by name
    select * from filled
)

select
    year,
    source,
    temperature_mean_c,
    normal_temperature_mean_c,
    temperature_mean_c - normal_temperature_mean_c as anomaly_temperature_mean_c
from years
