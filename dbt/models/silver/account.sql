-- Account dimension, scoped per government unit (local charts of accounts differ).
-- Built from distinct code/name pairs seen in transactions.

select
    {{ ml_surrogate_key(['government_unit_id', 'account_code', 'account_name']) }} as account_id,
    government_unit_id,
    account_code                                     as source_code,
    coalesce(account_name, account_code)              as name,
    cast(null as text)                          as ucoa_code,  -- MN OSA UCOA mapping later; never overwrite local codes
    'unmapped'                                  as mapping_status,
    count(*)                                        as occurrence_count
from {{ ref('int_payments_unioned') }}
where account_code is not null or account_name is not null
group by government_unit_id, account_code, account_name
