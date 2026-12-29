-- Ported from dq/tests/assert_payroll_component_present.sql (DQ-owned) for RC-04; pay_component -> payroll_component.
-- HARD FAIL: every payroll row has a payroll_component; non-payroll rows have none.
-- Unknown components are allowed but are masked (fail closed) by assert_gold_payroll_non_gross_masked.
select
    transaction_id,
    transaction_type,
    payroll_component
from {{ ref('transaction') }}
where
    (transaction_type = 'payroll' and payroll_component is null)
    or (transaction_type <> 'payroll' and payroll_component is not null)
