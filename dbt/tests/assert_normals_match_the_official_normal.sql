-- The monthly mean of our 1991-2020 normal stays within 0.75 °C of the official ЦГО normal of the same month.
-- It caught NASA POWER: with its temperatures in the mean, January was 1.1 °C too cold (-4.29 vs -3.2 °C); without
-- them every month is within 0.51 °C (ERA5 is ~0.5 °C cooler than the station in summer).
-- Only on the real 1991-2020 data: the CI sample has other normal years (dbt vars), so there it returns no rows.
with normals as (
    select
        month,
        avg((temperature_min_c + temperature_max_c) / 2) as temperature_mean_c
    from {{ ref('mart_normals') }}
    group by month
),

official as (
    select distinct
        month,
        normal_temperature_mean_c
    from {{ ref('mart_cgo_monthly') }}
    where normal_temperature_mean_c is not null
)

select
    normals.month,
    normals.temperature_mean_c,
    official.normal_temperature_mean_c
from normals
inner join official using (month)
where
    {{ var('normal_first_year') }} = 1991
    and {{ var('normal_last_year') }} = 2020
    and abs(normals.temperature_mean_c - official.normal_temperature_mean_c) > 0.75
