-- One row per (UTC day, model, daily variable) of the newest forecast: the mean / min / max over the ensemble
-- members (control included) and their number. Days are UTC days (`timezone=GMT`): a Kyiv day would need the
-- hourly members (decision 2026-12-04). Units by variable: °C, mm, km/h (wind).
select
    source,
    model,
    time as utc_date,
    variable,
    mean as member_mean,
    min as member_min,
    max as member_max,
    members,
    grid_latitude,
    grid_longitude,
    ingested_at
from {{ source('raw', 'open_meteo_seasonal_ec46') }}
