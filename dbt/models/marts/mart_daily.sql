-- One row per Kyiv day: the observed consensus while it has the day, then the forecast consensus.
-- Every day the observed data does not have (the newest days, a gap) comes from the forecast, which includes
-- 7 past days (Open-Meteo `past_days`).
with observed as (
    select
        'observed' as kind,
        *
    from {{ ref('cns_daily_observed') }}
    -- A day with rain only (before 1940, the station without temperatures) is not a day of this table.
    where temperature_sources > 0
),

forecast as (
    select
        'forecast' as kind,
        forecast_days.*
    from {{ ref('cns_daily_forecast') }} as forecast_days
    where forecast_days.kyiv_date not in (select observed.kyiv_date from observed)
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
    precipitation_sources,
    wet_sources,
    -- Forecast days only: the observed days have no chance of rain (null).
    precipitation_probability_pct,
    probability_sources,
    weather_code,
    wind_speed_ms,
    wind_direction_deg,
    sources,
    temperature_sources,
    source_names
from days
