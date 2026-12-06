-- The UV index is never negative. 20 is a sanity bound, not a measured top: the WHO scale has no top (11+ is
-- "Extreme"). A null passes: the page shows "–".
select *
from {{ ref('stg_open_meteo_current') }}
where uv_index not between 0 and 20
