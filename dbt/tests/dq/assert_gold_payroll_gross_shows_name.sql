-- VENDORED from dq/tests/assert_gold_payroll_gross_shows_name.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL: payroll gross-pay rows show the employee name (Charles decision relayed by ML Data,
-- Dec 13 2026, per Minn. Stat. 13.43 subd. 2(a)(1); attorney review pending),
-- BUT only where an employee name exists in silver. A gross row whose silver payee is blank, a
-- placeholder ('Payroll', 'Journal Entry') or a source-redacted label names no employee: it must be
-- masked, or shown as the literal 'Payroll' (lead decision). Revised Dec 14 2026 after AE noted the
-- earlier version conflicted with failing closed when no employee is named.
with x as (
    select
        g.transaction_id,
        g.payee_name,
        g.is_masked,
        t.payee_raw,
        (
            btrim(coalesce(t.payee_raw, '')) <> ''
            and upper(btrim(t.payee_raw)) not in ('PAYROLL', 'JOURNAL ENTRY')
            and t.payee_raw !~* 'redacted'
        ) as has_employee_name
    from {{ ref('transaction_public') }} as g
    inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
    where
        g.transaction_type = 'payroll'
        and g.payroll_component = 'gross'
)

select * from x
where (
    has_employee_name
    and (
        is_masked
        or payee_name is null
        or btrim(payee_name) = ''
        or payee_name = '{{ var("masked_payee_label", "Private individual") }}'
    )
)
or (
    not has_employee_name
    and upper(btrim(coalesce(payee_raw, ''))) <> 'PAYROLL'
    and (is_masked is not true or payee_name <> '{{ var("masked_payee_label", "Private individual") }}')
)
