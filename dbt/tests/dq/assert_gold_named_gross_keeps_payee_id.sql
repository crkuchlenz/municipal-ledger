-- VENDORED from dq/tests/assert_gold_named_gross_keeps_payee_id.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (lead alignment, Dec 14 2026): named payroll gross rows keep the employee name, gross amount and
-- payee_id (the surrogate; 13.43 subd. 2(a) lists employee identification number as public, never the SSN).
-- Fails if gold payee_id differs from silver payee_id, or the amount differs from silver.
select
    g.transaction_id,
    g.payee_name,
    g.payee_id,
    t.payee_id as silver_payee_id,
    g.amount,
    t.amount as silver_amount
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
where
    g.transaction_type = 'payroll'
    and g.payroll_component = 'gross'
    and not g.is_masked
    and g.payee_name <> 'Payroll'
    and (
        g.payee_id is distinct from t.payee_id
        or g.amount is distinct from cast(t.amount as numeric(14, 2))
    )
