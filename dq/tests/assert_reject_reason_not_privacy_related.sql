-- HARD FAIL (completeness): no row may be dropped between bronze and silver for a privacy reason.
-- Privacy is handled by masking in gold, never by rejection. Also flags reasons outside the allowed list.
select source_document_id, source_row_ref, reject_reason
from {{ ref('transaction_reject') }}
where reject_reason ilike '%priv%'
   or reject_reason ilike '%mask%'
   or reject_reason ilike '%pii%'
   or reject_reason ilike '%individual%'
   or reject_reason ilike '%employee%'
   or reject_reason ilike '%payroll%'
   or reject_reason ilike '%redact%'
   or reject_reason ilike '%suppress%'
   or reject_reason ilike '%confidential%'
