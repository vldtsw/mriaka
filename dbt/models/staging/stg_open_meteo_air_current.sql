-- One row: the air quality now (the CAMS European model), the hour that starts at time_utc.
select
    source,
    model,
    time as time_utc,
    interval_s,
    european_aqi,
    pm2_5 as pm2_5_ugm3,
    pm10 as pm10_ugm3,
    nitrogen_dioxide as nitrogen_dioxide_ugm3,
    ozone as ozone_ugm3,
    sulphur_dioxide as sulphur_dioxide_ugm3,
    grid_latitude,
    grid_longitude,
    ingested_at
from {{ source('raw', 'open_meteo_air_current') }}
