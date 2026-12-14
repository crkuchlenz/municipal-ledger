-- Government units (counties, cities, townships, school districts, special districts).
-- PoC: maintained as a seed (seeds/government_unit_seed.csv). Natural text ids like 'mn-ramsey-county'
-- keep staging models readable and are stable across environments and a later Iceberg move.

select
    cast(government_unit_id as text) as government_unit_id,
    cast(name as text)               as name,
    cast(unit_type as text)          as unit_type,
    cast(state as text)              as state,
    cast(fips_county as text)        as fips_county,
    cast(osa_entity_id as text)      as osa_entity_id,
    cast(parent_unit_id as text)     as parent_unit_id,
    cast(access_channel as text)     as access_channel
from {{ ref('government_unit_seed') }}
