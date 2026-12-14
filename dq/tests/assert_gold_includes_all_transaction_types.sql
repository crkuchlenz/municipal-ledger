-- HARD FAIL (completeness): every transaction_type present in silver is present in gold with the same
-- row count (payroll and journal entries included).
with s as (select transaction_type, count(*) n from {{ ref('transaction') }} group by 1),
     g as (select transaction_type, count(*) n from {{ ref('payment_public') }} group by 1)
select coalesce(s.transaction_type, g.transaction_type) as transaction_type, s.n as silver_rows, g.n as gold_rows
from s full outer join g using (transaction_type)
where coalesce(s.n, 0) <> coalesce(g.n, 0)
