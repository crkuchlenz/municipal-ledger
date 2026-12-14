-- RECONCILE silver -> gold: masking must not drop or change rows or amounts. HARD FAIL.
-- Gold keeps every silver transaction (masked payees keep their amount), so per document:
--   count and sum(amount) in gold.payment_public = silver.transaction. Tolerance: 0 rows, $0.01.
with s as (
    select source_document_id, count(*) as n, coalesce(sum(amount), 0) as total
    from {{ ref('transaction') }} group by source_document_id
),
g as (
    select source_document_id, count(*) as n, coalesce(sum(amount), 0) as total
    from {{ ref('payment_public') }} group by source_document_id
)
select coalesce(s.source_document_id, g.source_document_id) as source_document_id,
       s.n as silver_rows, g.n as gold_rows, s.total as silver_total, g.total as gold_total
from s
full outer join g using (source_document_id)
where coalesce(s.n, 0) <> coalesce(g.n, 0)
   or abs(coalesce(s.total, 0) - coalesce(g.total, 0)) > {{ var('dq_recon_amount_tolerance', 0.01) }}
