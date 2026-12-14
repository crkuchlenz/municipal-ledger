-- HARD FAIL (privacy): a masked row's payee_name must not equal the raw payee text.
select g.transaction_id
from {{ ref('payment_public') }} g
join {{ ref('transaction') }} t using (transaction_id)
where g.is_masked
  and upper(btrim(g.payee_name)) = upper(btrim(t.payee_raw))
  and upper(btrim(t.payee_raw)) <> 'PRIVATE INDIVIDUAL'
