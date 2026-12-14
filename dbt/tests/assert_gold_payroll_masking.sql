-- Payroll: non-gross components are always masked; gross rows without an employee name are masked.
select transaction_id, payroll_component, payee_name
from {{ ref('transaction_public') }}
where transaction_type = 'payroll'
  and not is_masked
  and (coalesce(payroll_component, 'unknown') <> 'gross' or payee_name = 'Payroll')
