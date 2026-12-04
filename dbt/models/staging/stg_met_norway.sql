-- One row per UTC time step of the newest MET Norway forecast: hourly for ~2.5 days, then every 6 hours.
-- Units from the API's meta.units: celsius, %, hPa, m/s, degrees, mm.
select
    source,
    'met_norway' as model,
    time as time_utc,
    air_temperature as temperature_c,
    relative_humidity as relative_humidity_pct,
    air_pressure_at_sea_level as pressure_msl_hpa,
    cloud_area_fraction as cloud_cover_pct,
    wind_speed as wind_speed_ms,
    wind_from_direction as wind_direction_deg,
    -- `next_1_hours`: the hour that STARTS at `time` (Open-Meteo is the opposite: the hour that ends at `time`).
    time as precipitation_start_utc,
    precipitation_amount_1h as precipitation_mm,
    symbol_code_1h as weather_symbol,
    -- `next_6_hours`: kept, but not used for Kyiv days (6-hour blocks do not end at Kyiv midnight).
    precipitation_amount_6h as precipitation_6h_mm,
    symbol_code_6h as weather_symbol_6h,
    latitude,
    longitude,
    api_updated_at,
    ingested_at
from {{ source('raw', 'met_norway') }}
