-- Grain check: one row per (government_unit_id, source_document_id, source_row_ref).
select
    government_unit_id,
    source_document_id,
    source_row_ref
from {{ ref('transaction') }}
group by government_unit_id, source_document_id, source_row_ref
having count(*) > 1
