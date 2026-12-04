-- One row per Kyiv day: the observed consensus while it has the day, then the forecast consensus.
-- The ~6-day archive gap is filled by the forecast's past days (Open-Meteo `past_days`).
with observed as (
    select 'observed' as kind, * from {{ ref('cns_daily_observed') }}
),

forecast as (
    select 'forecast' as kind, * from {{ ref('cns_daily_forecast') }}
    where kyiv_date > (select max(kyiv_date) from observed)
),

days as (
    select * from observed
    union all by name
    select * from forecast
)

select
    kyiv_date,
    kind,
    temperature_min_c,
    temperature_min_c_low,
    temperature_min_c_high,
    temperature_max_c,
    temperature_max_c_low,
    temperature_max_c_high,
    precipitation_mm,
    precipitation_mm_low,
    precipitation_mm_high,
    wet_sources,
    weather_code,
    wind_speed_ms,
    wind_direction_deg,
    sources,
    source_names
from days
