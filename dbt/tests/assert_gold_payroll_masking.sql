-- Payroll: lines that name a person are masked unless they are gross pay.
-- Round 3 (lead): rows whose source payee is the placeholder 'Payroll' are shown as
-- payee_name 'Payroll', payee_type 'aggregate', is_masked = false (no person named).
select
    g.transaction_id,
    g.payroll_component,
    g.payee_name
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
where
    g.transaction_type = 'payroll'
    and upper(trim(coalesce(t.payee_raw, ''))) <> 'PAYROLL'
    and not g.is_masked
    and coalesce(g.payroll_component, 'unknown') <> 'gross'

union all

-- placeholder rows must show 'Payroll', be unmasked, and be payee_type 'aggregate'
select
    g.transaction_id,
    g.payroll_component,
    g.payee_name
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
where
    g.transaction_type = 'payroll'
    and upper(trim(t.payee_raw)) = 'PAYROLL'
    and (g.is_masked or g.payee_name <> 'Payroll' or g.payee_type <> 'aggregate')
