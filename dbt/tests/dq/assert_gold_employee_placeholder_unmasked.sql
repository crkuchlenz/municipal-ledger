-- VENDORED from dq/tests/assert_gold_employee_placeholder_unmasked.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (lead decision, Dec 14 2026): the reimbursement payee that is literally 'Employee' is an
-- aggregate placeholder like 'Payroll' and stays unmasked, shown as 'Employee', payee_type 'aggregate'. Lead alignment
-- Dec 14 2026: keeps its surrogate ids
-- like 'Payroll'; they must be the single placeholder's ids (see assert_gold_placeholder_ids_constant.sql).
-- Only the exact value 'Employee' (trimmed, case-insensitive) on non-payroll rows qualifies.
select
    g.transaction_id,
    g.transaction_type,
    g.payee_name,
    g.is_masked,
    g.payee_id,
    g.payee_alias_id,
    t.payee_raw
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
where
    upper(btrim(coalesce(t.payee_raw, ''))) = 'EMPLOYEE'
    and g.transaction_type <> 'payroll'
    and (
        g.is_masked
        or g.payee_name <> 'Employee'
        or g.payee_type <> 'aggregate'
        or g.payee_id is distinct from t.payee_id
        or g.payee_alias_id is distinct from t.payee_alias_id
    )
