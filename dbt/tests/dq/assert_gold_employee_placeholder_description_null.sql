-- VENDORED from dq/tests/assert_gold_employee_placeholder_description_null.sql (DQ-owned, re-sync from dq/). Adapted
-- names: payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (lead decision, Dec 14 2026): description is ALWAYS NULL on 'Employee' reimbursement rows,
-- because reimbursement memos may name the person or say why. Also: a payee that merely CONTAINS
-- 'employee' but is not exactly 'Employee' is not treated as the placeholder.
select
    g.transaction_id,
    g.description,
    g.payee_name,
    g.is_masked,
    t.payee_raw
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
where (
    upper(btrim(coalesce(t.payee_raw, ''))) = 'EMPLOYEE'
    and g.transaction_type <> 'payroll'
    and g.description is not null
)
or (
    t.payee_raw ilike '%employee%'
    and upper(btrim(t.payee_raw)) <> 'EMPLOYEE'
    and g.payee_name = 'Employee'
)
