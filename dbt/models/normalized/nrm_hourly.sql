-- Every hourly source in one table, in common units, with the Kyiv wall-clock time and the Kyiv day of each value.
-- The only place where UTC becomes Europe/Kyiv (decision 2026-12-04); the time zone rules handle DST.
-- Units: °C, %, mm, cm (snow), hPa, m/s (wind; Open-Meteo gives km/h), degrees, WMO weather code.
with open_meteo as (
    select * from {{ ref('stg_open_meteo_archive') }}
    union all by name  -- by column name: a new or moved staging column cannot shift the others
    select * from {{ ref('stg_open_meteo_forecast') }}
),

hourly as (
    select
        source,
        model,
        time_utc,
        precipitation_start_utc,
        temperature_c,
        relative_humidity_pct,
        dew_point_c,
        apparent_temperature_c,
        precipitation_mm,
        precipitation_probability_pct,  -- forecast only; null in the archive (union all by name)
        snowfall_cm,
        pressure_msl_hpa,
        cloud_cover_pct,
        wind_speed_kmh / 3.6 as wind_speed_ms,
        wind_direction_deg,
        weather_code,
        grid_latitude,
        grid_longitude,
        ingested_at
    from open_meteo

    union all

    select
        met.source,
        met.model,
        met.time_utc,
        met.precipitation_start_utc,
        met.temperature_c,
        met.relative_humidity_pct,
        null as dew_point_c,
        null as apparent_temperature_c,
        met.precipitation_mm,
        null as precipitation_probability_pct,
        null as snowfall_cm,
        met.pressure_msl_hpa,
        met.cloud_cover_pct,
        met.wind_speed_ms,
        met.wind_direction_deg,
        symbols.wmo_code as weather_code,
        met.latitude as grid_latitude,
        met.longitude as grid_longitude,
        met.ingested_at
    from {{ ref('stg_met_norway') }} as met
    -- `partlycloudy_night` → `partlycloudy`: the day / night ending only changes the icon.
    left join {{ ref('met_norway_symbols') }} as symbols
        on regexp_replace(met.weather_symbol, '_(day|night|polartwilight)$', '') = symbols.symbol
)

select
    source,
    model,
    time_utc,
    time_utc at time zone 'Europe/Kyiv' as time_kyiv,
    -- Instant variables (temperature, wind, ...) belong to the Kyiv day of their own time.
    cast(time_utc at time zone 'Europe/Kyiv' as date) as kyiv_date,
    -- Precipitation, snowfall and the weather code belong to the Kyiv day in which their hour STARTS. Each staging
    -- model says when that is: Open-Meteo's value at 00:00 Kyiv is rain of 23:00-24:00 of the day before;
    -- MET Norway's value at 23:00 Kyiv is rain of 23:00-24:00 of the same day.
    cast(precipitation_start_utc at time zone 'Europe/Kyiv' as date) as precipitation_kyiv_date,
    -- The hour itself, for the hourly consensus (cns_hourly_forecast groups rain by it).
    precipitation_start_utc,
    temperature_c,
    relative_humidity_pct,
    dew_point_c,
    apparent_temperature_c,
    precipitation_mm,
    precipitation_probability_pct,
    snowfall_cm,
    pressure_msl_hpa,
    cloud_cover_pct,
    wind_speed_ms,
    wind_direction_deg,
    weather_code,
    grid_latitude,
    grid_longitude,
    ingested_at
from hourly
