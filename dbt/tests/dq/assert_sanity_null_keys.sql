-- RC-04 sanity check: null keys.
-- HARD FAIL: key and lineage columns must be populated in silver.transaction and gold.transaction_public.
select
    'silver.transaction' as relation,
    transaction_id,
    concat_ws(
        ',',
        case when transaction_id is null then 'transaction_id' end,
        case when government_unit_id is null then 'government_unit_id' end,
        case when source_document_id is null then 'source_document_id' end,
        case when source_row_ref is null or btrim(source_row_ref) = '' then 'source_row_ref' end,
        case when dlt_load_id is null then 'dlt_load_id' end,
        case when ingested_at is null then 'ingested_at' end
    ) as null_keys
from {{ ref('transaction') }}
where
    transaction_id is null
    or government_unit_id is null
    or source_document_id is null
    or source_row_ref is null
    or btrim(source_row_ref) = ''
    or dlt_load_id is null
    or ingested_at is null

union all

select
    'gold.transaction_public' as relation,
    transaction_id,
    concat_ws(
        ',',
        case when transaction_id is null then 'transaction_id' end,
        case when government_unit_id is null then 'government_unit_id' end,
        case when source_document_id is null then 'source_document_id' end
    ) as null_keys
from {{ ref('transaction_public') }}
where
    transaction_id is null
    or government_unit_id is null
    or source_document_id is null
