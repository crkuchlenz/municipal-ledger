-- HARD FAIL: transaction_date outside the source document's stated period.
-- Only checked when silver.source_document.period_start/period_end are populated;
-- assert_source_document_period_populated.sql (warn) reports documents lacking a period.
select t.transaction_id, t.source_document_id, t.transaction_date, d.period_start, d.period_end
from {{ ref('transaction') }} t
join {{ ref('source_document') }} d using (source_document_id)
where (d.period_start is not null and t.transaction_date < d.period_start)
   or (d.period_end   is not null and t.transaction_date > d.period_end)
