-- RC-04 replacement for legacy dq/tests/assert_gold_includes_all_transaction_types.sql (gold.payment_public retired).
-- HARD FAIL (completeness): every transaction_type present in silver is present in gold with the same
-- row count (payroll and journal entries included).
with s as (
    select
        transaction_type,
        count(*) as n
    from {{ ref('transaction') }}
    group by transaction_type
),

g as (
    select
        transaction_type,
        count(*) as n
    from {{ ref('transaction_public') }}
    group by transaction_type
)

select
    s.n as silver_rows,
    g.n as gold_rows,
    coalesce(s.transaction_type, g.transaction_type) as transaction_type
from s
full outer join g on s.transaction_type = g.transaction_type
where coalesce(s.n, 0) <> coalesce(g.n, 0)
