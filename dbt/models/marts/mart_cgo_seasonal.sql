-- ЦГО's monthly means as season means: the Seasons block of the History page. Winter is December of the year before
-- to February, so a winter belongs to the year of its January (the WMO convention). A season with a month missing
-- has no row: a mean of two months would be a different season.
select
    cast(case when month = 12 then year + 1 else year end as integer) as season_year,
    case
        when month in (12, 1, 2) then 'winter'
        when month in (3, 4, 5) then 'spring'
        when month in (6, 7, 8) then 'summer'
        else 'autumn'
    end as season,
    avg(temperature_mean_c) as temperature_mean_c
from {{ ref('mart_cgo_monthly') }}
where temperature_mean_c is not null
group by all
having count(*) = 3
