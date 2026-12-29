-- RC-04 freshness companion: source last-updated metadata.
{{ config(severity='warn') }}
-- WARN when the source reports an update newer than our latest complete bronze load, i.e. the county
-- published changes we have not loaded. Uses bronze.ramsey_source_metadata (proposed for RC-02; it does not
-- exist yet). Until that table exists this test returns one row saying the metadata is not recorded.
-- Freshness of the load itself is checked by dbt source freshness (_bronze__sources.yml).
{%- set meta = adapter.get_relation(database=source('bronze', 'ramsey_expenditures').database,
                                    schema=source('bronze', 'ramsey_expenditures').schema,
                                    identifier='ramsey_source_metadata') %}
{%- if meta is none %}
    select 'source_last_updated_metadata_not_recorded' as problem
{%- else %}
with latest_complete as (
    select max(cast(ingested_at as timestamptz)) as loaded_at
    from {{ source('bronze', 'ramsey_expenditures') }}
    where {{ bronze_is_complete_fy_load() }}
),

source_meta as (
    select max(cast(source_rows_updated_at as timestamptz)) as source_updated_at
    from {{ meta }}
)

select
    'source_updated_after_latest_complete_load' as problem,
    m.source_updated_at,
    l.loaded_at
from source_meta as m
cross join latest_complete as l
where m.source_updated_at > l.loaded_at
{%- endif %}
