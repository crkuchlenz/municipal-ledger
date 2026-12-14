-- Masking never alters date, amount, government unit, fund, department or account.
select g.transaction_id
from {{ ref('transaction_public') }} g
join {{ ref('transaction') }} t on t.transaction_id = g.transaction_id
left join {{ ref('fund') }} fu on fu.fund_id = t.fund_id
left join {{ ref('department') }} dp on dp.department_id = t.department_id
left join {{ ref('account') }} ac on ac.account_id = t.account_id
where g.transaction_date is distinct from t.transaction_date
   or g.amount is distinct from t.amount
   or g.government_unit_id is distinct from t.government_unit_id
   or g.fund_code is distinct from fu.source_code
   or g.department_code is distinct from dp.source_code
   or g.account_code is distinct from ac.source_code
