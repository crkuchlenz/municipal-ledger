-- VENDORED from dq/tests/assert_gold_masks_non_org_payees.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (privacy): anything not confidently organization/government must be masked by default,
-- EXCEPT payroll gross-pay rows, which show the employee name (Charles decision, Minn. Stat. 13.43;
-- attorney review pending).
select
    transaction_id,
    transaction_type,
    payroll_component,
    payee_type,
    is_masked,
    payee_name
from {{ ref('transaction_public') }}
where
    payee_type not in ('organization', 'government')
    and not (transaction_type = 'payroll' and payroll_component = 'gross' and is_masked is not true)
    and not (payee_name = 'Employee' and is_masked is not true)
    and not (transaction_type = 'payroll' and payee_name = 'Payroll' and is_masked is not true)
    and (is_masked is not true or payee_name <> '{{ var("masked_payee_label", "Private individual") }}')
