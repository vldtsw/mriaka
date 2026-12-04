-- The current weather file must hold exactly one row. Returns a row (= the test fails) when it does not.
select count(*) as rows
from {{ ref('stg_open_meteo_current') }}
having count(*) <> 1
