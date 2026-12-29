-- Ported from dq/tests/assert_transaction_unique_source_row.sql (DQ-owned) for RC-04.
-- HARD FAIL: one silver row per (government_unit_id, source_document_id, source_row_ref), the silver grain.
select
    government_unit_id,
    source_document_id,
    source_row_ref,
    count(*) as n
from {{ ref('transaction') }}
group by government_unit_id, source_document_id, source_row_ref
having count(*) > 1
