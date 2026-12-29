-- Source documents: provenance anchor for every transaction.
-- No bronze source-document registry exists yet, so this is derived from the distinct
-- source_document_id values seen in staged rows. For Ramsey, ingestion sets source_document_id
-- to the Socrata dataset id ('4htu-nawa'), so this is dataset-level provenance.
-- If ingestion starts writing bronze.source_document (per file: sha256, URL, retrieved_at),
-- switch this model to read it and keep the same output columns.

with docs as (
    select
        source_document_id,
        government_unit_id,
        source_system,
        min(ingested_at) as first_ingested_at,
        max(ingested_at) as last_ingested_at,
        min(payment_date) as period_start,
        max(payment_date) as period_end,
        count(distinct dlt_load_id) as load_count
    from {{ ref('int_payments_unioned') }}
    group by source_document_id, government_unit_id, source_system
)

select  -- noqa: ST06
    source_document_id,
    government_unit_id,
    source_system,
    case
        when source_system like '%socrata%' or source_system like '%portal%' then 'portal'
        when source_system like '%csv%' then 'csv_export'
        when source_system like '%pdf%' then 'pdf_warrant_list'
        when source_system like '%mgdpa%' then 'mgdpa_response'
        else 'other'
    end as channel,
    case
        when source_system = 'ramsey_socrata_expenditures'
            then 'https://data.ramseycountymn.gov/d/' || source_document_id
    end as source_url,
    first_ingested_at,
    last_ingested_at,
    cast(null as text) as sha256,   -- not captured yet (needs per-extract file hash from ingestion)
    period_start,
    period_end,
    load_count
from docs
