-- Department dimension, scoped per government unit (local charts of accounts differ).
-- Built from distinct code/name pairs seen in transactions.

select
    {{ ml_surrogate_key(['government_unit_id', 'department_code', 'department_name']) }} as department_id,
    government_unit_id,
    department_code                                     as source_code,
    coalesce(department_name, department_code)              as name,
    count(*)                                        as occurrence_count
from {{ ref('int_payments_unioned') }}
where department_code is not null or department_name is not null
group by government_unit_id, department_code, department_name
