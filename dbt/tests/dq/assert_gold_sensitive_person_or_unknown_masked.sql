-- VENDORED from dq/tests/assert_gold_sensitive_person_or_unknown_masked.sql (DQ-owned, re-sync from dq/). Adapted
-- names: payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (privacy, lead decision Dec 13 2026): in a sensitive context, a person-like or unknown payee
-- is masked, and gold.is_sensitive_context must be true wherever the independent keyword match is true.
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
    g.is_sensitive_context
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
inner join sens as s on g.transaction_id = s.transaction_id
left join {{ ref('int_payee_classification') }} as pc on t.payee_alias_id = pc.payee_alias_id
where
    g.is_sensitive_context is not true
    or (
        g.transaction_type <> 'payroll'
        and upper(btrim(coalesce(t.payee_raw, ''))) <> 'EMPLOYEE'   -- aggregate placeholder (lead, Dec 14 2026)
        and coalesce(pc.payee_type, 'unknown') not in ('organization', 'government')
        and (
            g.is_masked is not true
            or g.payee_name <> '{{ var("masked_payee_label", "Private individual") }}'
            or g.payee_id is not null or g.payee_alias_id is not null
        )
    )
