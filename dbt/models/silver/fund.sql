-- Fund dimension, scoped per government unit (local charts of accounts differ).
-- Built from distinct code/name pairs seen in transactions.

select
    {{ ml_surrogate_key(['government_unit_id', 'fund_code', 'fund_name']) }} as fund_id,
    government_unit_id,
    fund_code                                     as source_code,
    coalesce(fund_name, fund_code)              as name,
    cast(null as text)                          as ucoa_fund_code,
    count(*)                                        as occurrence_count
from {{ ref('int_payments_unioned') }}
where fund_code is not null or fund_name is not null
group by government_unit_id, fund_code, fund_name
