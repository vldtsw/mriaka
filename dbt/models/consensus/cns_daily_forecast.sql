-- The 7-day forecast: one row per Kyiv day, the consensus of every forecast model that has the complete day.
-- Votes: the 7 Open-Meteo Forecast models + MET Norway (8 independent models). Ensembles are not here: they are only
-- for "Months" (PLAN: ECMWF Ensemble would be a second ECMWF vote). A model past its horizon, or a half day at the
-- edge, is not complete and does not vote, so `sources` drops at the end of the 16 days.
with votes as (
    select *
    from {{ ref('nrm_daily_by_model') }}
    where is_complete
        and source in ('open_meteo_forecast', 'met_norway')
),

{{ daily_consensus('votes') }}
