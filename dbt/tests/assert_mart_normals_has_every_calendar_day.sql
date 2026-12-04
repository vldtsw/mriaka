-- The normals cover every calendar day of the leap year 2000 (366 days). A missing day means the observed data
-- has a hole in 1991-2020 wider than the ±7-day window.
select count(*) as days
from {{ ref('mart_normals') }}
having count(*) <> 366
