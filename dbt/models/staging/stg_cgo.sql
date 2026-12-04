-- ЦГО ім. Срезневського (the Central Geophysical Observatory of Ukraine): the official monthly values of the Kyiv
-- station (33345). `kind` = observed (`year` given) or normal_1991_2020 (`year` is null). Mean temperature 1881+,
-- precipitation only for the last two years on the page.
select
    source,
    station_id,
    year,
    month,
    variable,
    unit,
    kind,
    value,
    ingested_at
from {{ source('raw', 'cgo') }}
