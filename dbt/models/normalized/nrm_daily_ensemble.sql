-- One row per (model, UTC day) of the "Months" ensembles: GEFS and GEM (~34-36 days) and EC46 (45 days).
-- Each value is the member mean, with `_low` / `_high` = the lowest / highest member. Units: °C, mm, m/s.
-- Days after a model's horizon (all values null) are not kept.
with members as (
    select * from {{ ref('stg_open_meteo_ensemble') }}
    union all by name  -- by column name: a new or moved staging column cannot shift the others
    select * from {{ ref('stg_open_meteo_seasonal_ec46') }}
),

days as (
    select
        source,
        model,
        utc_date,
        max(members) as members,
        {{ member_stats('temperature_2m_min', 'temperature_min_c') }},
        {{ member_stats('temperature_2m_max', 'temperature_max_c') }},
        {{ member_stats('temperature_2m_mean', 'temperature_mean_c') }},
        {{ member_stats('precipitation_sum', 'precipitation_mm') }},
        {{ member_stats('wind_speed_10m_max', 'wind_speed_max_ms', factor='1 / 3.6') }}
    from members
    group by source, model, utc_date
)

select *
from days
where temperature_min_c is not null
    and temperature_max_c is not null
