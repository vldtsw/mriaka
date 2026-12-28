-- One row per reading of the Kyiv station in 1856-1880 (ClimUAsd-stn.v2 of the Ukrainian Hydrometeorological
-- Institute), °C: at 7, 12, 14 and 21 h until 1869, then at 7, 13 and 21 h. `kyiv_date` is the local day in the
-- station's journal.
select
    source,
    station_id,
    time_utc,
    orig_date as kyiv_date,
    value as temperature_c,
    ingested_at
from {{ source('raw', 'uhmi_climuasd') }}
