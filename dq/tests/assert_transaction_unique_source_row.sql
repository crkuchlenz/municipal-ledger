-- HARD FAIL: one silver row per (source_document_id, source_row_ref).
select source_document_id, source_row_ref, count(*) as n
from {{ ref('transaction') }}
group by source_document_id, source_row_ref
having count(*) > 1
