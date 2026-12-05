-- One row per (model, UTC hour): the newest forecast of 7 models, 7 past days + 16 days ahead.
select
    source,
    model,
    time as time_utc,
    {{ open_meteo_hourly_columns() }},
    -- Only the forecast has it (not ERA5), so it is not in the shared macro. Like precipitation, it is for the
    -- PRECEDING hour: "Probability of precipitation with more than 0.1 mm of the preceding hour"
    -- (open-meteo.com/en/docs).
    precipitation_probability as precipitation_probability_pct,
    grid_latitude,
    grid_longitude,
    ingested_at
from (
    from {{ source('raw', 'open_meteo_forecast') }}
    -- TODO: remove this union and read the source directly once the data branch stores precipitation_probability.
    -- The ingest that stores it and this model went live together (2026-12-05), and Open-Meteo's daily limit (HTTP 429)
    -- then stopped the forecast download, so the raw file had no such column and the whole dbt build failed. A union
    -- by name with an empty row set adds the column as null when the file does not have it yet, and changes nothing
    -- when it has it.
    union all by name
    select null::double as precipitation_probability
    where false
)
