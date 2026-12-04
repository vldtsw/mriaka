-- The past, one row per Kyiv day: the observed consensus, how many sources it has (the sources that existed
-- that day, so a chart can show "sources: N" and the jumps when a source starts), and the anomaly = the day's value
-- minus the normal of its calendar day.
select
    observed.kyiv_date,
    observed.sources,
    observed.temperature_sources,
    observed.source_names,
    observed.temperature_source_names,
    observed.temperature_min_c,
    observed.temperature_max_c,
    observed.precipitation_mm,
    observed.precipitation_sources,
    normals.temperature_min_c as normal_temperature_min_c,
    normals.temperature_max_c as normal_temperature_max_c,
    normals.precipitation_mm as normal_precipitation_mm,
    observed.temperature_min_c - normals.temperature_min_c as anomaly_temperature_min_c,
    observed.temperature_max_c - normals.temperature_max_c as anomaly_temperature_max_c,
    observed.precipitation_mm - normals.precipitation_mm as anomaly_precipitation_mm
from {{ ref('cns_daily_observed') }} as observed
left join {{ ref('mart_normals') }} as normals
    on normals.calendar_day = {{ calendar_day('observed.kyiv_date') }}
-- A day with rain only (before 1940, the station without temperatures) has no place on a temperature chart.
where observed.temperature_sources > 0
