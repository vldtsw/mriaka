{#
    The calendar day of a date on the leap year 2000: 2026-12-05 → 2000-12-05, 1996-02-29 → 2000-02-29.
    The key of every "same day of the year" table (normals, on this day), so 29 February is a normal day too.
#}
{% macro calendar_day(date_column) %}
    make_date(2000, month({{ date_column }}), day({{ date_column }}))
{% endmacro %}
