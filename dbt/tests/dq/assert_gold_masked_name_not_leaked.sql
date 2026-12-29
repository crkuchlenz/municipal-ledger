-- RC-04 replacement for legacy dq/tests/assert_gold_masked_name_not_leaked.sql (gold.payment_public retired).
-- HARD FAIL (privacy): a masked row's payee_name must not equal the raw payee text.
select g.transaction_id
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
where
    g.is_masked
    and upper(btrim(g.payee_name)) = upper(btrim(t.payee_raw))
    and upper(btrim(t.payee_raw)) <> 'PRIVATE INDIVIDUAL'
