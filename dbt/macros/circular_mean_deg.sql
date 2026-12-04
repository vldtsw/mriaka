{#
    The mean of directions in degrees (an aggregate): the mean of 350° and 10° is 0°, not 180°.
    Each direction becomes a unit vector; the mean vector's angle is the mean direction, in [0, 360).
    When the vectors cancel out (90° and 270°) there is no mean direction: the result is null.
#}
{% macro circular_mean_deg(column) %}
    case
        when sqrt(pow(avg(sin(radians({{ column }}))), 2) + pow(avg(cos(radians({{ column }}))), 2)) < 1e-6 then null
        -- atan2 gives (-180, 180]; + 360 and % 360 make it [0, 360). Round before the last % 360, so that 359.97
        -- becomes 0.0, not 360.0, and the result has no float noise (12.300000000000011).
        else round((degrees(atan2(avg(sin(radians({{ column }}))), avg(cos(radians({{ column }}))))) + 360) % 360, 1) % 360
    end
{% endmacro %}
