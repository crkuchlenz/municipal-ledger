-- VENDORED from dq/tests/assert_gold_sensitive_alias_org_named_everywhere.sql (DQ-owned, re-sync from dq/). Adapted
-- names: payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (hybrid sensitive-context rule): clearly organizational / government payees stay named on
-- ALL their rows, even if the alias appears in a sensitive context. Non-payroll rows, not source-redacted.
with sens_rows as (
    select distinct t.payee_alias_id
    from {{ ref('transaction') }} as t
    left join {{ ref('fund') }} as f on t.fund_id = f.fund_id
    left join {{ ref('department') }} as d on t.department_id = d.department_id
    left join {{ ref('account') }} as ac on t.account_id = ac.account_id
    inner join {{ ref('sensitive_context_keywords') }} as k
        on {{ sensitive_context_row_match('f.name', 'd.name', 'ac.name', 't.description', 'k.keyword') }}
)

select
    g.transaction_id,
    t.payee_alias_id,
    g.payee_name,
    g.is_masked,
    pc.payee_type
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
inner join sens_rows as sa on t.payee_alias_id = sa.payee_alias_id
inner join {{ ref('int_payee_classification') }} as pc on t.payee_alias_id = pc.payee_alias_id
where
    g.transaction_type <> 'payroll'
    and pc.payee_type in ('organization', 'government')
    and not pc.is_source_redacted
    and (g.is_masked or g.payee_name is distinct from pc.name_norm)
