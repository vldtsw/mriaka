-- One row per report of station 33345 (WMO) in NOAA GHCNh, 1881+ (temperatures from the 1930s). Times are UTC.
-- Reports are irregular: ~8 a day in the 1960s-1990s (synop), up to ~50 in the 2010s (METAR every 30 minutes).
-- Units: °C, hPa, m/s, degrees, mm, %. Raw values are kept; `temperature_is_valid` says if a temperature may be used.
select
    source,
    station_id,
    time as time_utc,
    temperature as temperature_c,
    temperature_quality_code,
    -- GHCNh documentation, section VI, Table 3 ("Legacy Codes"): 0 / 1 / 4 / 5 / 9 = passed checks, A = "flagged as
    -- suspect, but accepted as good value", U = "replaced with edited value"; 2 / 3 / 6 / 7 = Suspect / Erroneous;
    -- the letters a-z = a failed QC check. An empty code: reports since 2026-04-01 that NOAA has not checked yet.
    -- The text "Null" (7 rows) is not an empty code: those values are impossible (−46.1 °C in June 1935).
    (
        temperature is not null
        and (temperature_quality_code is null or temperature_quality_code in ('0', '1', '4', '5', '9', 'A', 'U'))
    ) as temperature_is_valid,
    dew_point_temperature as dew_point_c,
    sea_level_pressure as pressure_msl_hpa,
    wind_direction as wind_direction_deg,
    wind_speed as wind_speed_ms,
    precipitation_12_hour as precipitation_12h_mm,
    relative_humidity as relative_humidity_pct,
    report_type,
    latitude,
    longitude,
    elevation,
    ingested_at
from {{ source('raw', 'noaa_ghcnh') }}
