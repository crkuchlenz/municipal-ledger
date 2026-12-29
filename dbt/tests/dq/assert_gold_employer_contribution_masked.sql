-- VENDORED from dq/tests/assert_gold_employer_contribution_masked.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (lead decision, Dec 14 2026): payroll rows classified employer_contribution stay MASKED
-- (no name, no ids) until Charles rules on Minn. Stat. 13.43 subd. 2(a). Literal 'Payroll' rows are
-- aggregate placeholders and are exempt (no person is named).
select
    g.transaction_id,
    g.payroll_component,
    g.payee_name,
    g.is_masked,
    g.payee_id,
    g.payee_alias_id
from {{ ref('transaction_public') }} as g
where
    g.transaction_type = 'payroll'
    and g.payroll_component = 'employer_contribution'
    and g.payee_name is distinct from 'Payroll'
    and (
        g.is_masked is not true
        or g.payee_name <> '{{ var("masked_payee_label", "Private individual") }}'
        or g.payee_id is not null
        or g.payee_alias_id is not null
    )
