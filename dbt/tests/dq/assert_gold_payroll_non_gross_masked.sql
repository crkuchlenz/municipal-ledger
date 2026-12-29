-- VENDORED from dq/tests/assert_gold_payroll_non_gross_masked.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (privacy): payroll lines that are NOT gross pay (deduction, benefit, garnishment, other,
-- unknown, or NULL component) keep their amount but have identity masked: masked label, no ids.
select
    transaction_id,
    payroll_component,
    payee_name,
    is_masked,
    payee_id,
    payee_alias_id
from {{ ref('transaction_public') }}
where
    transaction_type = 'payroll'
    and payroll_component is distinct from 'gross'
    and payee_name is distinct from 'Payroll'   -- literal 'Payroll' names no person: unmasked (lead, Dec 13 2026)
    and (
        is_masked is not true
        or payee_name <> '{{ var("masked_payee_label", "Private individual") }}'
        or payee_id is not null
        or payee_alias_id is not null
    )
