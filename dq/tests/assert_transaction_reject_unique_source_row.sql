-- HARD FAIL: a rejected source row is recorded once (latest decision wins upstream).
select source_document_id, source_row_ref, count(*) as n
from {{ ref('transaction_reject') }}
group by source_document_id, source_row_ref
having count(*) > 1
