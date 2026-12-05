-- One row per calendar day and year. Two rows would mean that the New Year rule put a day into two windows of the
-- same year.
select
    calendar_day,
    year,
    count(*) as rows
from {{ ref('mart_this_day_by_year') }}
group by calendar_day, year
having count(*) > 1
