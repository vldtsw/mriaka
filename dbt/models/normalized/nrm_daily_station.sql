-- Station 33345 (Kyiv), one vote, one row per day with temperatures or rain (decision 2026-12-04, evidence in PLAN.md):
-- 1. GHCN-Daily, when TMIN and TMAX both passed QC: max / min thermometers, so they catch the peak between reports
--    (TMAX was 0.4-1.0 °C above the highest GHCNh report). The station's own day, close to the Kyiv day.
-- 2. Else GHCNh, when the Kyiv day has a valid report in each of its eight 3-hour blocks: min / max of the reports.
--    This fills the gaps of GHCN-Daily after 2000 and the days after it ends (2025-08).
-- Rain only from GHCN-Daily PRCP: GHCNh has no daily totals, only scattered 12-hour sums. A day can have rain and
-- no temperatures (`temperature_series` null): the station then votes on rain only.
with ghcnd as (
    select
        date as kyiv_date,
        max(value) filter (where element = 'TMIN') as temperature_min_c,
        max(value) filter (where element = 'TMAX') as temperature_max_c,
        max(value) filter (where element = 'PRCP') as precipitation_mm
    from {{ ref('stg_noaa_ghcnd') }}
    where passed_qc
        and element in ('TMIN', 'TMAX', 'PRCP')
    group by date
),

ghcnh as (
    select
        cast(time_utc at time zone 'Europe/Kyiv' as date) as kyiv_date,
        min(temperature_c) as temperature_min_c,
        max(temperature_c) as temperature_max_c,
        count(distinct hour(time_utc at time zone 'Europe/Kyiv') // 3) as blocks
    from {{ ref('stg_noaa_ghcnh') }}
    where temperature_is_valid
    group by kyiv_date
),

days as (
    select
        coalesce(ghcnd.kyiv_date, ghcnh.kyiv_date) as kyiv_date,
        case
            when ghcnd.temperature_min_c is not null and ghcnd.temperature_max_c is not null then 'noaa_ghcnd'
            when ghcnh.blocks = 8 then 'noaa_ghcnh'
        end as temperature_series,
        ghcnd.temperature_min_c as ghcnd_min_c,
        ghcnd.temperature_max_c as ghcnd_max_c,
        ghcnh.temperature_min_c as ghcnh_min_c,
        ghcnh.temperature_max_c as ghcnh_max_c,
        ghcnd.precipitation_mm
    from ghcnd
    full outer join ghcnh using (kyiv_date)
)

select
    kyiv_date,
    temperature_series,
    case temperature_series
        when 'noaa_ghcnd' then ghcnd_min_c
        when 'noaa_ghcnh' then ghcnh_min_c
    end as temperature_min_c,
    case temperature_series
        when 'noaa_ghcnd' then ghcnd_max_c
        when 'noaa_ghcnh' then ghcnh_max_c
    end as temperature_max_c,
    precipitation_mm
from days
where temperature_series is not null
    or precipitation_mm is not null
