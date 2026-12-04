-- One row per Kyiv day: the archive (ERA5) while it has the complete day, then the equal mean of the forecast models.
-- Only complete model-days count, so a model past its horizon (or a half day at the edge) never pulls the mean.
with complete as (
    select * from {{ ref('nrm_daily_by_model') }}
    where is_complete
),

archive as (
    select
        kyiv_date,
        'archive' as kind,
        temperature_min_c,
        temperature_max_c,
        precipitation_mm,
        1 as sources,
        model as source_names
    from complete
    where source = 'open_meteo_archive'
),

forecast as (
    select
        kyiv_date,
        'forecast' as kind,
        -- Equal mean: one vote per model. No weights in the MVP.
        avg(temperature_min_c) as temperature_min_c,
        avg(temperature_max_c) as temperature_max_c,
        avg(precipitation_mm) as precipitation_mm,
        count(*) as sources,
        string_agg(model, ',' order by model) as source_names
    from complete
    where source = 'open_meteo_forecast'
        -- The ~6-day archive gap is filled by the forecast's past days.
        and kyiv_date > (select max(kyiv_date) from archive)
    group by kyiv_date
)

select * from archive
union all
select * from forecast
