-- One row per UTC hour: the air quality of the CAMS European model, 2013 .. yesterday. Not on a page yet.
select
    source,
    model,
    time as time_utc,
    european_aqi,
    pm2_5 as pm2_5_ugm3,
    pm10 as pm10_ugm3,
    nitrogen_dioxide as nitrogen_dioxide_ugm3,
    ozone as ozone_ugm3,
    sulphur_dioxide as sulphur_dioxide_ugm3,
    carbon_monoxide as carbon_monoxide_ugm3,
    ammonia as ammonia_ugm3,
    dust as dust_ugm3,
    alder_pollen as alder_pollen_grains_m3,
    birch_pollen as birch_pollen_grains_m3,
    grass_pollen as grass_pollen_grains_m3,
    mugwort_pollen as mugwort_pollen_grains_m3,
    ragweed_pollen as ragweed_pollen_grains_m3,
    grid_latitude,
    grid_longitude,
    ingested_at
from {{ source('raw', 'open_meteo_air_archive') }}
