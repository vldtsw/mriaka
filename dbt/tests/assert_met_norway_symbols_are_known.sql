-- Every MET Norway symbol in the data has a WMO code in the seed met_norway_symbols. A new symbol from MET (or a
-- new ending after `_`) returns a row here, instead of a silent null weather code.
select distinct met.weather_symbol
from {{ ref('stg_met_norway') }} as met
left join {{ ref('met_norway_symbols') }} as symbols
    on regexp_replace(met.weather_symbol, '_(day|night|polartwilight)$', '') = symbols.symbol
where met.weather_symbol is not null
    and symbols.symbol is null
