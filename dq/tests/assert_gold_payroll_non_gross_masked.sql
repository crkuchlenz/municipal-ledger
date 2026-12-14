-- HARD FAIL (privacy): payroll lines that are NOT gross pay (deduction, benefit, garnishment, other,
-- unknown, or NULL component) keep their amount but have identity masked: masked label, no ids.
select transaction_id, pay_component, payee_name, is_masked, payee_id, payee_alias_id
from {{ ref('payment_public') }}
where transaction_type = 'payroll'
  and pay_component is distinct from 'gross'
  and (is_masked is not true
       or payee_name <> '{{ var("masked_payee_label", "Private individual") }}'
       or payee_id is not null
       or payee_alias_id is not null)
