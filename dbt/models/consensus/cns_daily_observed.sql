-- The past: one row per Kyiv day, the consensus of the sources that observed (or reanalysed) that day.
-- One vote per source: the ERA5 family is one vote (PLAN). Now: ERA5 only (1940+). After stage 6 the station 33345
-- (1881+; GHCNh, else GHCN-Daily) and NASA POWER (1981+) join here, so `sources` says how many existed that day.
with votes as (
    select *
    from {{ ref('nrm_daily_by_model') }}
    where is_complete
        and source = 'open_meteo_archive'
),

{{ daily_consensus('votes') }}
