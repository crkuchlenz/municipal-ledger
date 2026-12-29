-- VENDORED from dq/tests/assert_gold_sensitive_description_null.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (privacy, lead decision Dec 13 2026): description is ALWAYS null on sensitive-context rows,
-- even when the payee is a named organization. Checked against gold's flag and an independent recompute.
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
    g.description,
    g.is_sensitive_context
from {{ ref('transaction_public') }} as g
left join sens as s on g.transaction_id = s.transaction_id
where
    (g.is_sensitive_context or s.transaction_id is not null)
    and g.description is not null
