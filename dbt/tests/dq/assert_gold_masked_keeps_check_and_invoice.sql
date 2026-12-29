-- RC-04 replacement for legacy dq/tests/assert_gold_masked_keeps_check_and_invoice.sql (gold.payment_public retired).
-- HARD FAIL (completeness of fields): masking must not blank check_number or invoice_number.
-- Current behaviour (Charles decision relayed by ML Data, Dec 13 2026): masked rows KEEP check and invoice numbers.
-- OPEN: whether to null check_number on masked payroll rows. If Charles decides to null it, update this test then.
select
    g.transaction_id,
    g.check_number as gold_check,
    t.check_number as silver_check,
    g.invoice_number as gold_invoice,
    t.invoice_number as silver_invoice
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
where
    g.check_number is distinct from t.check_number
    or g.invoice_number is distinct from t.invoice_number
