-- "Months": the 45-day outlook, one row per UTC day, with the normal of the calendar day and the anomaly. The
-- outlook's day is a UTC day and the normal's is a Kyiv day: 2-3 hours apart, small next to a 45-day forecast.
select
    extended.utc_date,
    extended.sources,
    extended.source_names,
    extended.temperature_min_c,
    extended.temperature_min_c_low,
    extended.temperature_min_c_high,
    extended.temperature_max_c,
    extended.temperature_max_c_low,
    extended.temperature_max_c_high,
    extended.temperature_mean_c,
    extended.precipitation_mm,
    extended.precipitation_mm_low,
    extended.precipitation_mm_high,
    extended.wind_speed_max_ms,
    normals.temperature_min_c as normal_temperature_min_c,
    normals.temperature_max_c as normal_temperature_max_c,
    normals.precipitation_mm as normal_precipitation_mm,
    extended.temperature_min_c - normals.temperature_min_c as anomaly_temperature_min_c,
    extended.temperature_max_c - normals.temperature_max_c as anomaly_temperature_max_c,
    extended.precipitation_mm - normals.precipitation_mm as anomaly_precipitation_mm
from {{ ref('cns_daily_extended') }} as extended
left join {{ ref('mart_normals') }} as normals
    on normals.calendar_day = {{ calendar_day('extended.utc_date') }}
