-- Every day from the first to the last is there. A gap means the archive is more days behind than the forecast's
-- past days cover, so a run of the ingest is missing.
with bounds as (
    select min(kyiv_date) as first_day, max(kyiv_date) as last_day from {{ ref('mart_daily') }}
),

every_day as (
    select cast(day as date) as kyiv_date
    from bounds, range(first_day, last_day + 1, interval 1 day) as t(day)
)

select every_day.kyiv_date
from every_day
anti join {{ ref('mart_daily') }} using (kyiv_date)
