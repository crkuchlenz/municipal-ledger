-- VENDORED from dq/tests/assert_gold_payroll_check_number_linkage.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (linkage risk, Dec 14 2026): masked non-gross payroll rows (deduction, benefit, garnishment,
-- employer_contribution, unknown) keep check_number. If a NAMED gross row shares that check_number, anyone can
-- tie an employee's private deduction/benefit/garnishment lines to their name.
-- Scope: same government unit and same check_number, non-blank check numbers.
select
    n.transaction_id as masked_payroll_row,
    n.payroll_component,
    n.check_number,
    g.transaction_id as named_gross_row
from {{ ref('transaction_public') }} as n
inner join {{ ref('transaction_public') }} as g
    on
        n.government_unit_id = g.government_unit_id
        and n.check_number = g.check_number
where
    n.transaction_type = 'payroll'
    and n.payroll_component is distinct from 'gross'
    and n.is_masked
    and g.transaction_type = 'payroll'
    and g.payroll_component = 'gross'
    and not g.is_masked
    and g.payee_name <> 'Payroll'
    and nullif(btrim(n.check_number), '') is not null
