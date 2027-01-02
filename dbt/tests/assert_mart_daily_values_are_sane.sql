-- A day is wrong when its min is above its max, the mean is outside its spread, the rain is negative, more sources
-- are wet than voted for rain, the chance of rain is not a percentage or has more votes than the day, or no source
-- is behind it.
-- 1e-9: the mean of equal votes can differ from them in the last float digit (0.2, 0.2, 0.2 → 0.20000000000000004).
select *
from {{ ref('mart_daily') }}
where temperature_min_c > temperature_max_c
    or temperature_min_c not between temperature_min_c_low - 1e-9 and temperature_min_c_high + 1e-9
    or temperature_max_c not between temperature_max_c_low - 1e-9 and temperature_max_c_high + 1e-9
    or precipitation_mm not between precipitation_mm_low - 1e-9 and precipitation_mm_high + 1e-9
    or precipitation_mm_low < 0
    or wet_sources > precipitation_sources
    or precipitation_probability_pct not between 0 and 100
    or probability_sources > sources
    or wind_direction_deg not between 0 and 360
    or sources < 1
