{#
    The dew point (°C) from the air temperature (°C) and the relative humidity (%): the Magnus formula over water,
    with a = 17.62 and b = 243.12 °C (the constants that WMO-No. 8 recommends; the citation is not checked here, the
    result is: tests compare it with Open-Meteo's own dew point).
    For a source without a dew point of its own (the current weather), so that the dew point, the temperature and
    the humidity on the page agree. Null when the humidity is null or 0.
#}
{% macro dew_point_c(temperature, humidity) %}
    case when ({{ humidity }}) > 0 then
        243.12 * (ln(({{ humidity }}) / 100) + 17.62 * ({{ temperature }}) / (243.12 + ({{ temperature }})))
        / (17.62 - (ln(({{ humidity }}) / 100) + 17.62 * ({{ temperature }}) / (243.12 + ({{ temperature }}))))
    end
{% endmacro %}
