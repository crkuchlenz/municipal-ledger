-- RC-04 replacement for legacy dq/tests/assert_gold_masked_fields_null.sql (gold.payment_public retired).
-- HARD FAIL (privacy): masked rows have description and payee_address NULL.
-- check_number and invoice_number are KEPT on masked rows (Charles decision relayed by ML Data, Dec 13 2026;
-- nulling check_number on masked payroll rows is an OPEN decision, see dq/payee_privacy_rule.md).
select
    transaction_id,
    description,
    payee_address
from {{ ref('transaction_public') }}
where
    (is_masked or (transaction_type = 'payroll' and payroll_component = 'gross'))
    and (description is not null or payee_address is not null)
