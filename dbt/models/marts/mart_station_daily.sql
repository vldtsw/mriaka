-- Station 33345 alone, one row per Kyiv day (1881+), keyed also by its calendar day: the source of the records of
-- mart_on_this_day and of the chart "this day in every year" on the History page. The station, not the consensus:
-- a mean of 2-3 sources is smoother than one source, so the chart and the records compare like with like.
select
    kyiv_date,
    {{ calendar_day('kyiv_date') }} as calendar_day,
    year(kyiv_date) as year,
    temperature_min_c,
    temperature_max_c,
    precipitation_mm
from {{ ref('nrm_daily_station') }}
