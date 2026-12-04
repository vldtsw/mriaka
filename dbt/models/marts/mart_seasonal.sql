-- "Months", the next 6 months (SEAS5): monthly anomalies as ECMWF gives them, against its own model climate.
select
    month_start,
    model,
    temperature_anomaly_k,
    precipitation_anomaly_mm,
    ingested_at
from {{ ref('stg_open_meteo_seasonal_seas5') }}
