-- The European air quality index starts at 0 and has no top (above 100 is "Extremely poor"). A null passes: the page
-- shows "–".
select
    time_utc,
    european_aqi
from {{ ref('stg_open_meteo_air_current') }}
where european_aqi < 0

union all

select
    time_utc,
    european_aqi
from {{ ref('stg_open_meteo_air_archive') }}
where european_aqi < 0
