-- One row per month of the newest SEAS5 forecast (ensemble mean), 6 months: anomalies against ECMWF's own model
-- climate, not against the 1991-2020 normal of this project. Units from `monthly_units`: K and mm (whether the
-- rain anomaly is per month or per day: не перевірено).
select
    source,
    model,
    time as month_start,
    temperature_2m_anomaly as temperature_anomaly_k,
    precipitation_anomaly as precipitation_anomaly_mm,
    grid_latitude,
    grid_longitude,
    ingested_at
from {{ source('raw', 'open_meteo_seasonal_seas5') }}
