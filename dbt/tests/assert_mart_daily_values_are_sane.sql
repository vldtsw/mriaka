-- A day is wrong when its min is above its max, the mean is outside its spread, the rain is negative, more sources
-- are wet than voted for rain, the chance of rain is not a percentage or has more votes than the day, or no source
-- is behind it.
select *
from {{ ref('mart_daily') }}
where temperature_min_c > temperature_max_c
    or temperature_min_c not between temperature_min_c_low and temperature_min_c_high
    or temperature_max_c not between temperature_max_c_low and temperature_max_c_high
    or precipitation_mm not between precipitation_mm_low and precipitation_mm_high
    or precipitation_mm_low < 0
    or wet_sources > precipitation_sources
    or precipitation_probability_pct not between 0 and 100
    or probability_sources > sources
    or wind_direction_deg not between 0 and 360
    or sources < 1
