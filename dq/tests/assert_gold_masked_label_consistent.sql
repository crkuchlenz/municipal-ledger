-- HARD FAIL (privacy): masked rows show exactly 'Private individual';
-- unmasked rows are org/government, or payroll gross-pay rows showing the employee name.
select transaction_id, transaction_type, pay_component, payee_type, is_masked, payee_name
from {{ ref('payment_public') }}
where (is_masked and payee_name <> '{{ var("masked_payee_label", "Private individual") }}')
   or (not is_masked and (btrim(payee_name) = '' or payee_name = '{{ var("masked_payee_label", "Private individual") }}'))
   or (not is_masked and payee_type not in ('organization', 'government')
       and not (transaction_type = 'payroll' and pay_component = 'gross'))
