-- Ported from dq/tests/assert_transaction_dates_within_document_period.sql (DQ-owned) for RC-04.
-- HARD FAIL: transaction_date outside the source document's stated period.
-- Only checked when silver.source_document.period_start/period_end are populated;
-- assert_source_document_period_populated.sql (warn) reports documents lacking a period.
-- Note: today period_start/period_end are derived from min/max payment_date, so this passes trivially
-- until ingestion records the stated period of each extract.
select
    t.transaction_id,
    t.source_document_id,
    t.transaction_date,
    d.period_start,
    d.period_end
from {{ ref('transaction') }} as t
inner join {{ ref('source_document') }} as d on t.source_document_id = d.source_document_id
where
    (d.period_start is not null and t.transaction_date < d.period_start)
    or (d.period_end is not null and t.transaction_date > d.period_end)
