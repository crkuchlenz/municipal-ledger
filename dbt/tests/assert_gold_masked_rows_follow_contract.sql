-- Masking contract (Charles, Dec 13 2026):
--  * non-payroll rows whose payee is individual, unknown, NULL type, or suppressed must be masked
--  * payroll rows are masked unless they are gross pay AND the source names the employee
--  * masked rows show 'Private individual' with NULL description, payee_address, payee_id, payee_alias_id
--  * masked rows KEEP check_number and invoice_number
select g.transaction_id
from {{ ref('transaction_public') }} g
join {{ ref('transaction') }} t on t.transaction_id = g.transaction_id
left join {{ ref('payee') }} p on p.payee_id = t.payee_id
where (
        (t.transaction_type <> 'payroll'
           and (coalesce(t.payee_type, 'unknown') in ('individual', 'unknown') or coalesce(p.is_suppressed, false)))
        or
        (t.transaction_type = 'payroll'
           and not (t.payroll_component = 'gross' and t.payee_raw is not null and upper(trim(t.payee_raw)) <> 'PAYROLL'))
      )
  and not g.is_masked

union all

select g.transaction_id
from {{ ref('transaction_public') }} g
where g.is_masked
  and (
        g.payee_name is distinct from '{{ var("masked_payee_label", "Private individual") }}'
     or g.description is not null
     or g.payee_address is not null
     or g.payee_id is not null
     or g.payee_alias_id is not null
  )

union all

-- kept fields must equal silver on masked rows
select g.transaction_id
from {{ ref('transaction_public') }} g
join {{ ref('transaction') }} t on t.transaction_id = g.transaction_id
where g.is_masked
  and (g.check_number is distinct from t.check_number or g.invoice_number is distinct from t.invoice_number)
