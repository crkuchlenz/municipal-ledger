-- VENDORED from dq/tests/assert_gold_gross_address_description_null.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (lead alignment, Dec 14 2026): payee_address and description are ALWAYS NULL on payroll gross rows,
-- named or not, including literal 'Payroll' gross rows.
select
    transaction_id,
    payee_name,
    payee_address,
    description
from {{ ref('transaction_public') }}
where
    transaction_type = 'payroll'
    and payroll_component = 'gross'
    and (payee_address is not null or description is not null)
