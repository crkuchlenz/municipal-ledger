-- RECONCILE silver totals to the total PRINTED on the source document / county report
-- (e.g. PDF register footer total, portal export summary). HARD FAIL where a printed total exists.
-- This is the check that catches rows lost BEFORE bronze (missed PDF pages, truncated export).
--
-- Needs: silver.source_document_control_total (source_document_id, control_total numeric(14,2),
--        control_total_source text) - populated by ingestion when the document shows a total.
-- Tolerance: var dq_recon_amount_tolerance (default 0.01).
-- Documents with no printed total are listed by the warn test below.

{% set tol = var('dq_recon_amount_tolerance', 0.01) %}

select
    c.source_document_id,
    c.control_total,
    coalesce(sum(t.amount), 0) as silver_total,
    c.control_total - coalesce(sum(t.amount), 0) as diff
from {{ ref('source_document_control_total') }} c
left join {{ ref('transaction') }} t using (source_document_id)
group by c.source_document_id, c.control_total
having abs(c.control_total - coalesce(sum(t.amount), 0)) > {{ tol }}
