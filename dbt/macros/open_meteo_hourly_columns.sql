{#
    The 11 hourly Open-Meteo variables, renamed so that each name says its unit (units from the API's
    `hourly_units`: the same for the archive and the forecast). No value is converted here.
    Valid time (open-meteo.com/en/docs, "Hourly Parameter Definition"): precipitation and snowfall are the sum of the
    PRECEDING hour, so their hour starts at `time - 1 hour` (`precipitation_start_utc`). weather_code is "instant for
    clouds and fog, preceding hour for precipitation". The other variables are instant values at `time`.
    The one change: a negative precipitation or snowfall becomes 0 (null stays null). The forecast of 5 Dec 2026
    00:17 had jma_seamless at −0.02 mm and −0.01 cm in six hours of 6 Dec, and the day's −0.12 mm stopped the
    pipeline at the test assert_mart_daily_values_are_sane. There cannot be less than no rain.
#}
{% macro open_meteo_hourly_columns() %}
    time - interval 1 hour as precipitation_start_utc,
    temperature_2m as temperature_c,
    relative_humidity_2m as relative_humidity_pct,
    dew_point_2m as dew_point_c,
    apparent_temperature as apparent_temperature_c,
    case when precipitation < 0 then 0.0 else precipitation end as precipitation_mm,
    case when snowfall < 0 then 0.0 else snowfall end as snowfall_cm,
    pressure_msl as pressure_msl_hpa,
    cloud_cover as cloud_cover_pct,
    wind_speed_10m as wind_speed_kmh,
    wind_direction_10m as wind_direction_deg,
    weather_code
{% endmacro %}
