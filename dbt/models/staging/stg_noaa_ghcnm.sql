-- One row per month of station 33345 in NOAA GHCN-Monthly v4 (unadjusted), °C: 1812 .. today, with no values from
-- June 1845 to 1853. Only the years before ЦГО are used (mart_stripes_yearly).
select
    source,
    station_id,
    year,
    month,
    value,
    -- readme.txt: a blank QC flag = no failed check; every letter is a failed one (July 1813 = 56.8 °C has "R").
    q_flag is null as passed_qc,
    ingested_at
from {{ source('raw', 'noaa_ghcnm') }}
