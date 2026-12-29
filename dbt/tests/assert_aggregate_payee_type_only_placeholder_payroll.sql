-- 'aggregate' is only for placeholder rows that name no person, and those rows are never masked:
--   * payroll rows whose source payee is the placeholder 'Payroll'
--   * non-payroll rows whose source payee is the placeholder 'Employee' (lead, Dec 14 2026)
-- Checked in silver.transaction and gold.transaction_public.
with s as (
    select
        t.*,
        (t.transaction_type = 'payroll' and upper(trim(coalesce(t.payee_raw, ''))) = 'PAYROLL')
        or (t.transaction_type <> 'payroll' and upper(btrim(coalesce(t.payee_raw, ''))) = 'EMPLOYEE') as is_placeholder
    from {{ ref('transaction') }} as t
)

select
    transaction_id,
    'silver' as layer
from s
where (payee_type = 'aggregate') <> is_placeholder

union all

select
    g.transaction_id,
    'gold' as layer
from {{ ref('transaction_public') }} as g
inner join s on g.transaction_id = s.transaction_id
where
    (g.payee_type = 'aggregate') <> s.is_placeholder
    or (s.is_placeholder and g.is_masked)
