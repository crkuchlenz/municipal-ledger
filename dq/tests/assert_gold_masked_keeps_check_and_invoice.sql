-- HARD FAIL (completeness of fields): masking must not blank check_number or invoice_number.
-- Charles decision relayed by ML Data, Dec 13 2026: masked rows KEEP check and invoice numbers.
select g.transaction_id, g.check_number as gold_check, t.check_number as silver_check,
       g.invoice_number as gold_invoice, t.invoice_number as silver_invoice
from {{ ref('payment_public') }} g
join {{ ref('transaction') }} t using (transaction_id)
where g.check_number is distinct from t.check_number
   or g.invoice_number is distinct from t.invoice_number
