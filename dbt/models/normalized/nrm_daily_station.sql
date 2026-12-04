-- Station 33345 (Kyiv), one vote, one row per day with temperatures or rain (decision 2026-12-04):
-- 1. GHCN-Daily, when TMIN and TMAX both passed QC: max / min thermometers, so they catch the peak between reports
--    (TMAX was 0.4-1.0 °C above the highest GHCNh report). The station's own day, close to the Kyiv day.
-- 2. Else GHCNh, when the Kyiv day has a valid report in each of its eight 3-hour blocks: min / max of the reports.
--    This fills the gaps of GHCN-Daily after 2000 and the days after it ends (2025-08: NOAA retired its GSOD feed).
--    Seven blocks are enough when the reports at 03 UTC (near the night minimum) and 12 UTC (near the afternoon
--    maximum) are there (decision 2026-12-04): NOAA misses one report on ~47 days a year, and on 995 complete days
--    (2021-2026) dropping one other report moved the min or max by 0.17 °C or less on average; dropping 12 UTC
--    lowered the max by 0.57 °C, dropping 03 UTC raised the min by 0.69 °C.
--    Each value needs only its own report (decision 2026-12-05): without 12 UTC the min is still exact, without
--    03 UTC the max is (1 415 complete days 2021-2026: mean shift 0.00 °C, p95 0.0, largest 0.4), so such a day keeps
--    one value. NOAA misses 12 UTC on ~110 days a year, and 40 days of 2025 got their min back this way.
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
        count(distinct hour(time_utc at time zone 'Europe/Kyiv') // 3) as blocks,
        bool_or(hour(time_utc at time zone 'UTC') = 3) as has_night_report,
        bool_or(hour(time_utc at time zone 'UTC') = 12) as has_afternoon_report
    from {{ ref('stg_noaa_ghcnh') }}
    where temperature_is_valid
    group by kyiv_date
),

-- A value of a GHCNh day counts with all 8 blocks, or with 7 when the report near it is there: 03 UTC for the min,
-- 12 UTC for the max.
ghcnh_values as (
    select
        kyiv_date,
        case when blocks = 8 or (blocks = 7 and has_night_report) then temperature_min_c end as temperature_min_c,
        case when blocks = 8 or (blocks = 7 and has_afternoon_report) then temperature_max_c end as temperature_max_c
    from ghcnh
),

days as (
    select
        coalesce(ghcnd.kyiv_date, ghcnh.kyiv_date) as kyiv_date,
        case
            when ghcnd.temperature_min_c is not null and ghcnd.temperature_max_c is not null then 'noaa_ghcnd'
            when ghcnh.temperature_min_c is not null or ghcnh.temperature_max_c is not null then 'noaa_ghcnh'
        end as temperature_series,
        ghcnd.temperature_min_c as ghcnd_min_c,
        ghcnd.temperature_max_c as ghcnd_max_c,
        ghcnh.temperature_min_c as ghcnh_min_c,
        ghcnh.temperature_max_c as ghcnh_max_c,
        ghcnd.precipitation_mm
    from ghcnd
    full outer join ghcnh_values as ghcnh using (kyiv_date)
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
