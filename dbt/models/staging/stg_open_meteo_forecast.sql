-- One row per (model, UTC hour): the newest forecast of 7 models, 7 past days + 16 days ahead.
select
    source,
    model,
    time as time_utc,
    {{ open_meteo_hourly_columns() }},
    grid_latitude,
    grid_longitude,
    ingested_at
from {{ source('raw', 'open_meteo_forecast') }}
