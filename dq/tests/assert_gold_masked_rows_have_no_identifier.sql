-- HARD FAIL (privacy, lead decision 0): masked gold rows carry NO identifier of any kind.
-- Also applies to payroll gross rows, which show the employee name but must not carry ids.
-- Checks the known id columns; assert_gold_no_hash_columns.sql covers hash columns existing at all.
select transaction_id, payee_id, payee_alias_id
from {{ ref('payment_public') }}
where (is_masked or (transaction_type = 'payroll' and pay_component = 'gross'))
  and (payee_id is not null or payee_alias_id is not null)
