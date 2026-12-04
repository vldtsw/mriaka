{#
    The 11 hourly Open-Meteo variables, renamed so that each name says its unit (units from the API's
    `hourly_units`: the same for the archive and the forecast). No value is converted here.
    Valid time (open-meteo.com/en/docs): precipitation and snowfall are the sum of the PRECEDING hour;
    the other variables are instant values at `time`.
#}
{% macro open_meteo_hourly_columns() %}
    temperature_2m as temperature_c,
    relative_humidity_2m as relative_humidity_pct,
    dew_point_2m as dew_point_c,
    apparent_temperature as apparent_temperature_c,
    precipitation as precipitation_mm,
    snowfall as snowfall_cm,
    pressure_msl as pressure_msl_hpa,
    cloud_cover as cloud_cover_pct,
    wind_speed_10m as wind_speed_kmh,
    wind_direction_10m as wind_direction_deg,
    weather_code
{% endmacro %}
