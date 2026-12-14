-- HARD FAIL: transaction_date in the future, or before a sane floor (var dq_date_floor, default 1990-01-01).
select transaction_id, government_unit_id, transaction_date
from {{ ref('transaction') }}
where transaction_date > current_date
   or transaction_date < date '{{ var("dq_date_floor", "1990-01-01") }}'
