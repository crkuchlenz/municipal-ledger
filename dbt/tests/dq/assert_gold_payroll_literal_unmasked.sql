-- VENDORED from dq/tests/assert_gold_payroll_literal_unmasked.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (lead decision Dec 13 2026): payroll rows whose payee is literally 'Payroll' name no person
-- and are unmasked, shown as 'Payroll'. Also: no row shows a source-redacted label.
select
    g.transaction_id,
    g.transaction_type,
    g.payroll_component,
    g.payee_name,
    g.is_masked,
    t.payee_raw
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
where (
    g.transaction_type = 'payroll'
    and upper(btrim(coalesce(t.payee_raw, ''))) = 'PAYROLL'
    and (g.is_masked or g.payee_name <> 'Payroll')
)
or g.payee_name ~* 'redacted'
or (g.transaction_type = 'payroll' and upper(btrim(coalesce(t.payee_raw, ''))) = 'JOURNAL ENTRY' and not g.is_masked)
