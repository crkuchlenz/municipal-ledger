-- VENDORED from dq/tests/assert_gold_masked_label_consistent.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (privacy): masked rows show exactly 'Private individual';
-- unmasked rows are org/government, or payroll gross-pay rows showing the employee name.
select
    transaction_id,
    transaction_type,
    payroll_component,
    payee_type,
    is_masked,
    payee_name
from {{ ref('transaction_public') }}
where
    (is_masked and payee_name <> '{{ var("masked_payee_label", "Private individual") }}')
    or (
        not is_masked
        and (btrim(payee_name) = '' or payee_name = '{{ var("masked_payee_label", "Private individual") }}')
    )
    or (
        not is_masked and payee_type not in ('organization', 'government')
        and not (transaction_type = 'payroll' and payroll_component = 'gross')
        and not (transaction_type = 'payroll' and payee_name = 'Payroll')
        and not (payee_name = 'Employee')
    )
