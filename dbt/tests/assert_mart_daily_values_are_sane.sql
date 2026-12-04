-- A day is wrong when its min is above its max, the rain is negative, or no model is behind it.
select *
from {{ ref('mart_daily') }}
where temperature_min_c > temperature_max_c
    or precipitation_mm < 0
    or sources < 1
