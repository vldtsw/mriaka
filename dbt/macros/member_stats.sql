{#
    One daily variable of an ensemble, from long rows (variable, member_mean, member_min, member_max) to three
    columns: the member mean, the lowest and the highest member. `factor` converts the unit (km/h → m/s: 1 / 3.6).
#}
{% macro member_stats(variable, name, factor=1) %}
    max(member_mean * {{ factor }}) filter (where variable = '{{ variable }}') as {{ name }},
    max(member_min * {{ factor }}) filter (where variable = '{{ variable }}') as {{ name }}_low,
    max(member_max * {{ factor }}) filter (where variable = '{{ variable }}') as {{ name }}_high
{% endmacro %}
