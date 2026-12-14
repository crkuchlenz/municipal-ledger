-- HARD FAIL (privacy): masked rows have description and payee_address NULL.
-- check_number and invoice_number are KEPT on masked rows (Charles decision relayed by ML Data, Dec 13 2026);
-- see assert_gold_masked_keeps_check_and_invoice.sql.
select transaction_id, description, payee_address
from {{ ref('payment_public') }}
where (is_masked or (transaction_type = 'payroll' and pay_component = 'gross'))
  and (description is not null or payee_address is not null)
