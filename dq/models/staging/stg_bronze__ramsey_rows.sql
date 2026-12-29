-- models/staging/stg_bronze__<source>_rows.sql  (SKETCH - one per bronze source table)
-- Purpose: give every reconciliation test ONE uniform bronze row contract, whatever the
-- source format (portal export, CSV, PDF extraction). Owned jointly with ML Ingestion / AE.
--
-- Required output columns:
--   source_document_id  bigint   (plan: bronze carries source_document_id)
--   source_row_ref      text     stable row/line/page ref inside the document
--   _dlt_load_id        text     (plan: bronze carries _dlt_load_id)
--   ingested_at         timestamptz
--   amount_parsed       numeric(14,2)  NULL if the raw amount cannot be parsed
--   is_transaction_candidate boolean   false for header/footer/total/blank rows the loader kept
--
-- Bronze is append-only, so the same document can be landed more than once. "Current" bronze =
-- rows from the latest _dlt_load_id per source_document_id.

with ranked as (
    select
        b.source_document_id,
        b.source_row_ref,                                   -- TODO: map from source (e.g. row number, PDF line id)
        b._dlt_load_id,
        b.ingested_at,
        {{ parse_amount('b.amount') }} as amount_parsed,    -- TODO: map raw amount column name
        true as is_transaction_candidate,                   -- TODO: source-specific header/total detection
        dense_rank() over (
            partition by b.source_document_id
            order by b._dlt_load_id desc
        ) as load_rank
    from {{ source('bronze', 'ramsey_transactions') }} b   -- TODO: real bronze table name
)
select source_document_id, source_row_ref, _dlt_load_id, ingested_at,
       amount_parsed, is_transaction_candidate
from ranked
where load_rank = 1
