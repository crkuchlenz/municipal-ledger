-- VENDORED from dq/tests/assert_gold_sensitive_org_named.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (privacy, lead decision Dec 13 2026): in a sensitive context (CLIENT etc.), a payee that
-- classification confidently calls organization/government stays NAMED. Recomputes the sensitive flag
-- independently of gold.is_sensitive_context. Non-payroll rows only.
with sens as (
    select distinct t.transaction_id
    from {{ ref('transaction') }} as t
    left join {{ ref('fund') }} as f on t.fund_id = f.fund_id
    left join {{ ref('department') }} as d on t.department_id = d.department_id
    left join {{ ref('account') }} as ac on t.account_id = ac.account_id
    inner join {{ ref('sensitive_context_keywords') }} as k
        on
            upper(
                coalesce(f.name, '')
                || ' '
                || coalesce(d.name, '')
                || ' '
                || coalesce(ac.name, '')
                || ' '
                || coalesce(t.description, '')
            )
            like '%' || k.keyword || '%'
)

select
    g.transaction_id,
    g.payee_name,
    g.is_masked,
    pc.payee_type
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
inner join sens as s on g.transaction_id = s.transaction_id
left join {{ ref('int_payee_classification') }} as pc on t.payee_alias_id = pc.payee_alias_id
where
    g.transaction_type <> 'payroll'
    and pc.payee_type in ('organization', 'government')
    and not pc.is_source_redacted
    and (g.is_masked or g.payee_name is distinct from pc.name_norm)
