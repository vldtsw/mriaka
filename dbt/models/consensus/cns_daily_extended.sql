-- "Months": one row per UTC day of the 45-day outlook, the equal mean of the ensemble models that reach that day
-- (EC46 + GEFS + GEM; one model = one vote). The spread is the whole member range: the lowest member of any model
-- and the highest. After the GEFS / GEM horizon (~34-36 days) only EC46 is left: `sources` = 1 (PLAN).
select
    utc_date,
    count(*) as sources,
    string_agg(model, ',' order by model) as source_names,
    avg(temperature_min_c) as temperature_min_c,
    min(temperature_min_c_low) as temperature_min_c_low,
    max(temperature_min_c_high) as temperature_min_c_high,
    avg(temperature_max_c) as temperature_max_c,
    min(temperature_max_c_low) as temperature_max_c_low,
    max(temperature_max_c_high) as temperature_max_c_high,
    avg(temperature_mean_c) as temperature_mean_c,
    avg(precipitation_mm) as precipitation_mm,
    min(precipitation_mm_low) as precipitation_mm_low,
    max(precipitation_mm_high) as precipitation_mm_high,
    avg(wind_speed_max_ms) as wind_speed_max_ms
from {{ ref('nrm_daily_ensemble') }}
group by utc_date
