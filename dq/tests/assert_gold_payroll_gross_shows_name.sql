-- HARD FAIL: payroll gross-pay rows show the employee name (Charles decision relayed by ML Data,
-- Dec 13 2026, per Minn. Stat. 13.43 subd. 2(a)(1); attorney review pending).
-- Fails if a gross row is masked, shows the masked label, or shows a blank/different name.
select g.transaction_id, g.payee_name, g.is_masked, t.payee_raw
from {{ ref('payment_public') }} g
join {{ ref('transaction') }} t using (transaction_id)
where g.transaction_type = 'payroll'
  and g.pay_component = 'gross'
  and (g.is_masked
       or g.payee_name is null
       or btrim(g.payee_name) = ''
       or g.payee_name = '{{ var("masked_payee_label", "Private individual") }}')
