-- Ported from dq/tests/assert_source_document_retrieved_at_not_future.sql (DQ-owned) for RC-04.
-- Renamed: current silver.source_document has no retrieved_at; last_ingested_at is the load timestamp.
-- HARD FAIL (provenance): the latest load time of a source document cannot be in the future.
select
    source_document_id,
    last_ingested_at
from {{ ref('source_document') }}
where last_ingested_at > now() + interval '1 day'
