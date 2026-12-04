{#
    The consensus of one Kyiv day from its votes (README "How the average is calculated"): every vote has the same weight.
    `votes` is the name of a CTE with one row per (kyiv_date, model): the daily values of one independent model or
    source (columns as in nrm_daily_by_model). The caller writes `with votes as (...), {{ daily_consensus('votes') }}`.
    - Numbers: the equal mean, and the spread next to it: `_low` / `_high` = the lowest / highest vote.
      `sources` = every vote; `temperature_sources` = the votes with temperatures (a station day can have rain only;
      NASA POWER never has them), and `temperature_source_names` names them.
    - Weather code (a category, not a number): the most common code; a tie goes to the more severe (higher) code.
    - Wind direction: the circular mean of the votes' directions.
    - Rain: the mean mm of the votes that have rain (`precipitation_sources`, M), and `wet_sources` = how many of
      them have a wet day ("rain in N of M models"). In the forecast M = `sources`; a station day can have no rain.
#}
{% macro mean_with_spread(column) %}
    avg(votes.{{ column }}) as {{ column }},
    min(votes.{{ column }}) as {{ column }}_low,
    max(votes.{{ column }}) as {{ column }}_high
{% endmacro %}

{% macro daily_consensus(votes) %}
most_common_code as (
    select kyiv_date, weather_code
    from {{ votes }}
    where weather_code is not null
    group by kyiv_date, weather_code
    qualify row_number() over (partition by kyiv_date order by count(*) desc, weather_code desc) = 1
)

select
    votes.kyiv_date,
    count(*) as sources,
    count(votes.temperature_max_c) as temperature_sources,
    string_agg(votes.model, ',' order by votes.model) as source_names,
    string_agg(votes.model, ',' order by votes.model) filter (where votes.temperature_max_c is not null)
        as temperature_source_names,
    {{ mean_with_spread('temperature_min_c') }},
    {{ mean_with_spread('temperature_max_c') }},
    {{ mean_with_spread('precipitation_mm') }},
    count(votes.precipitation_mm) as precipitation_sources,
    count(*) filter (where votes.is_wet_day) as wet_sources,
    any_value(most_common_code.weather_code) as weather_code,
    avg(votes.wind_speed_mean_ms) as wind_speed_ms,
    {{ circular_mean_deg('votes.wind_direction_deg') }} as wind_direction_deg
from {{ votes }} as votes
left join most_common_code using (kyiv_date)
group by votes.kyiv_date
{% endmacro %}
