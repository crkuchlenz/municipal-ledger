-- VENDORED from dq/tests/assert_gold_sensitive_alias_masked_everywhere.sql (DQ-owned, re-sync from dq/). Adapted
-- names: payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (privacy, hybrid sensitive-context rule, Dec 13 2026): if a payee alias appears on ANY
-- sensitive-context row and it is person-like or unknown (not confidently organization/government),
-- it is masked on ALL of its rows, including ordinary (non-sensitive) rows. Otherwise the named
-- ordinary rows could be tied to the masked client rows through amounts, dates or check numbers.
-- Exceptions: payroll gross-pay rows (employee name shown, Minn. Stat. 13.43) and literal 'Payroll'.
-- Sensitive rows are recomputed independently from the keyword seed.
with sens_rows as (
    select distinct
        t.transaction_id,
        t.payee_alias_id
    from {{ ref('transaction') }} as t
    left join {{ ref('fund') }} as f on t.fund_id = f.fund_id
    left join {{ ref('department') }} as d on t.department_id = d.department_id
    left join {{ ref('account') }} as ac on t.account_id = ac.account_id
    inner join {{ ref('sensitive_context_keywords') }} as k
        on {{ sensitive_context_row_match('f.name', 'd.name', 'ac.name', 't.description', 'k.keyword') }}
),

sens_alias as (select distinct payee_alias_id from sens_rows)

select
    g.transaction_id,
    t.payee_alias_id,
    g.payee_name,
    g.is_masked,
    pc.payee_type
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
inner join sens_alias as sa on t.payee_alias_id = sa.payee_alias_id
left join {{ ref('int_payee_classification') }} as pc on t.payee_alias_id = pc.payee_alias_id
where
    coalesce(pc.payee_type, 'unknown') not in ('organization', 'government')
    and not (g.transaction_type = 'payroll' and g.payroll_component = 'gross')
    and not (g.transaction_type = 'payroll' and upper(btrim(coalesce(t.payee_raw, ''))) = 'PAYROLL')
    -- aggregate placeholder
    and not (g.transaction_type <> 'payroll' and upper(btrim(coalesce(t.payee_raw, ''))) = 'EMPLOYEE')
    and (
        g.is_masked is not true
        or g.payee_name <> '{{ var("masked_payee_label", "Private individual") }}'
        or g.payee_id is not null or g.payee_alias_id is not null
    )
