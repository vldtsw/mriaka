-- The warming stripes of the History page: the mean temperature of each year and its difference from the official
-- 1991-2020 normal. ЦГО's year means (mart_cgo_yearly, 1881+); before its first year the mean of the 12 months of NOAA
-- GHCN-Monthly, the same station: in 1881-1884 the two differ by 0.01 °C on average, so the series join without a
-- correction (docs/sources.md «GHCNm v4»). Only years with 12 good months: 1814-1844 and 1854-1880; 1812 misses
-- January, July 1813 failed NOAA's check, 1845-1853 are a gap. The trend chart shows these years too; its
-- sentence is fitted on ЦГО alone (mart_cgo_yearly).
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

years as (
    select * from ghcnm
    union all by name
    select * from cgo
)

select
    year,
    source,
    temperature_mean_c,
    normal_temperature_mean_c,
    temperature_mean_c - normal_temperature_mean_c as anomaly_temperature_mean_c
from years
