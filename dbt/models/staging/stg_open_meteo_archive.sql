-- One row per UTC hour: ERA5 reanalysis for the grid point near Kyiv, 1940 .. today - ~6 days.
select
    source,
    model,
    time as time_utc,
    {{ open_meteo_hourly_columns() }},
    grid_latitude,
    grid_longitude,
    ingested_at
from {{ source('raw', 'open_meteo_archive') }}
