-- HARD FAIL (privacy): anything not confidently organization/government must be masked by default,
-- EXCEPT payroll gross-pay rows, which show the employee name (Charles decision, Minn. Stat. 13.43;
-- attorney review pending).
select transaction_id, transaction_type, pay_component, payee_type, is_masked, payee_name
from {{ ref('payment_public') }}
where payee_type not in ('organization', 'government')
  and not (transaction_type = 'payroll' and pay_component = 'gross')
  and (is_masked is not true or payee_name <> '{{ var("masked_payee_label", "Private individual") }}')
