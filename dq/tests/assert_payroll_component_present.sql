-- HARD FAIL: every payroll row has a pay_component; non-payroll rows have none.
-- Unknown components are allowed but are masked (fail closed) by assert_gold_payroll_non_gross_masked.
select transaction_id, transaction_type, pay_component
from {{ ref('transaction') }}
where (transaction_type = 'payroll' and pay_component is null)
   or (transaction_type <> 'payroll' and pay_component is not null)
