-- The 7-day forecast: one row per Kyiv day, the consensus of every forecast model that has the complete day.
-- Votes: the 7 Open-Meteo Forecast models + MET Norway (8 independent models). Ensembles are not here: they are only
-- for "Months" (ECMWF Ensemble would be a second ECMWF vote). A model past its horizon, or a half day at the
-- edge, is not complete and does not vote, so `sources` drops at the end of the 16 days.
with votes as (
    select *
    from {{ ref('nrm_daily_by_model') }}
    where is_complete
        and source in ('open_meteo_forecast', 'met_norway')
),

days as (
    with {{ daily_consensus('votes') }}
),

-- The chance of rain or snow: only the forecast has it, so it is not in daily_consensus (the observed days use it
-- too). The equal mean of the votes that have it (`probability_sources`): jma_seamless and MET Norway do not.
probability as (
    select
        kyiv_date,
        avg(precipitation_probability_pct) as precipitation_probability_pct,
        count(precipitation_probability_pct) as probability_sources
    from votes
    group by kyiv_date
)

select
    days.*,
    probability.precipitation_probability_pct,
    probability.probability_sources
from days
inner join probability using (kyiv_date)
