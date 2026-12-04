-- The past: one row per Kyiv day, the consensus of the sources that observed (or reanalysed) that day.
-- Votes (nrm_daily_observed): station 33345 (1881+), ERA5 (1940+), NASA POWER (1981+), so `sources` says how many
-- existed that day, and the history can show "sources: N".
with votes as (
    select * from {{ ref('nrm_daily_observed') }}
),

{{ daily_consensus('votes') }}
