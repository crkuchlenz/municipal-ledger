-- VENDORED from dq/tests/assert_gold_placeholder_ids_constant.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (lead alignment, Dec 14 2026): aggregate placeholder rows ('Payroll', 'Employee') keep surrogate ids,
-- and those ids must identify the single placeholder, never a person. Within one government unit and placeholder,
-- gold must show exactly one distinct payee_id and one distinct payee_alias_id, and they must equal silver's.
with p as (
    select
        g.transaction_id,
        g.government_unit_id,
        g.payee_name,
        g.payee_id,
        g.payee_alias_id,
        t.payee_id as silver_payee_id,
        t.payee_alias_id as silver_alias_id
    from {{ ref('transaction_public') }} as g
    inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
    where
        g.payee_type = 'aggregate'
        and g.payee_name in ('Payroll', 'Employee')
),

multi as (
    select
        government_unit_id,
        payee_name
    from p
    group by government_unit_id, payee_name
    having count(distinct payee_id) > 1 or count(distinct payee_alias_id) > 1
)

select
    p.transaction_id,
    p.payee_name,
    p.payee_id,
    p.payee_alias_id,
    'not_constant' as problem
from p inner join multi on p.government_unit_id = multi.government_unit_id and p.payee_name = multi.payee_name
union all
select
    transaction_id,
    payee_name,
    payee_id,
    payee_alias_id,
    'differs_from_silver' as problem
from p
where
    payee_id is distinct from silver_payee_id
    or payee_alias_id is distinct from silver_alias_id
