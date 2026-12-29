-- RC-04 sanity check: duplicate transactions.
-- HARD FAIL: transaction_id must be unique in silver.transaction and in gold.transaction_public.
select
    'silver.transaction' as relation,
    transaction_id,
    count(*) as n
from {{ ref('transaction') }}
group by transaction_id
having count(*) > 1

union all

select
    'gold.transaction_public' as relation,
    transaction_id,
    count(*) as n
from {{ ref('transaction_public') }}
group by transaction_id
having count(*) > 1
