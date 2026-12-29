-- Masking never alters date, amount, government unit, fund, department or account.
select g.transaction_id
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
left join {{ ref('fund') }} as fu on t.fund_id = fu.fund_id
left join {{ ref('department') }} as dp on t.department_id = dp.department_id
left join {{ ref('account') }} as ac on t.account_id = ac.account_id
where
    g.transaction_date is distinct from t.transaction_date
    or g.amount is distinct from t.amount
    or g.government_unit_id is distinct from t.government_unit_id
    or g.fund_code is distinct from fu.source_code
    or g.department_code is distinct from dp.source_code
    or g.account_code is distinct from ac.source_code
