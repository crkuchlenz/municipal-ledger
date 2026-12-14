-- Deprecated gold.payment_public view must equal gold.transaction_public.
(select * from {{ ref('payment_public') }} except select * from {{ ref('transaction_public') }})
union all
(select * from {{ ref('transaction_public') }} except select * from {{ ref('payment_public') }})
