{#
    A value between two hours, on a straight line: `weight` = 0 gives `before`, 1 gives `after`, 0.25 gives the
    value a quarter of the way. Without `after` (the last hour of a model) the value is `before`.
    Open-Meteo makes the 15-minute values of a model from its hourly values in the same way
    (docs/sources.md «More votes for "now"»).
#}
{% macro interpolate(before, after, weight) %}
    ({{ before }} + {{ weight }} * (coalesce({{ after }}, {{ before }}) - {{ before }}))
{% endmacro %}

{#
    A direction between two hours, in degrees [0, 360): the angle of the weighted sum of the two unit vectors, so
    350° and 10° halfway give 0°, not 180°. Two opposite directions halfway have no direction: the result is null.
#}
{% macro interpolate_deg(before, after, weight) %}
    {%- set after_or_before = 'coalesce(' ~ after ~ ', ' ~ before ~ ')' -%}
    {%- set x = '((1 - ' ~ weight ~ ') * cos(radians(' ~ before ~ ')) + ' ~ weight ~ ' * cos(radians(' ~ after_or_before ~ ')))' -%}
    {%- set y = '((1 - ' ~ weight ~ ') * sin(radians(' ~ before ~ ')) + ' ~ weight ~ ' * sin(radians(' ~ after_or_before ~ ')))' -%}
    case
        when sqrt(pow({{ x }}, 2) + pow({{ y }}, 2)) < 1e-6 then null
        -- As circular_mean_deg: [0, 360), rounded before the last % 360.
        else round((degrees(atan2({{ y }}, {{ x }})) + 360) % 360, 1) % 360
    end
{% endmacro %}
