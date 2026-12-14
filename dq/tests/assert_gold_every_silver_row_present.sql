-- HARD FAIL (completeness): every silver.transaction row appears in gold, and gold has no extra rows.
-- Row-level, so it catches a dropped row even if another row were duplicated.
select 'missing_from_gold' as problem, t.transaction_id, t.transaction_type
from {{ ref('transaction') }} t
left join {{ ref('payment_public') }} g using (transaction_id)
where g.transaction_id is null
union all
select 'extra_in_gold', g.transaction_id, g.transaction_type
from {{ ref('payment_public') }} g
left join {{ ref('transaction') }} t using (transaction_id)
where t.transaction_id is null
