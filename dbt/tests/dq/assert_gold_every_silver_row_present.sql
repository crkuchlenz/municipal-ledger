-- RC-04 replacement for legacy dq/tests/assert_gold_every_silver_row_present.sql (gold.payment_public retired).
-- HARD FAIL (completeness): every silver.transaction row appears in gold.transaction_public, and gold has no extra
-- rows.
-- Row-level, so it catches a dropped row even if another row were duplicated.
select
    'missing_from_gold' as problem,
    t.transaction_id,
    t.transaction_type
from {{ ref('transaction') }} as t
left join {{ ref('transaction_public') }} as g on t.transaction_id = g.transaction_id
where g.transaction_id is null
union all
select
    'extra_in_gold' as problem,
    g.transaction_id,
    g.transaction_type
from {{ ref('transaction_public') }} as g
left join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
where t.transaction_id is null
