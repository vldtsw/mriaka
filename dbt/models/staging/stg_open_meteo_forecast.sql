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
from {{ source('raw', 'open_meteo_forecast') }}
