-- Fail closed: an unmasked row must be a confidently classified organization or government payee,
-- and must not show the masked label.
select
    g.transaction_id,
    g.payee_type,
    g.payee_name
from {{ ref('transaction_public') }} as g
where
    not g.is_masked
    and g.transaction_type <> 'payroll'
    and g.payee_type <> 'aggregate'   -- 'Employee' placeholder rows are unmasked aggregates (lead, Dec 14 2026)
    and (
        g.payee_type not in ('organization', 'government')
        or g.payee_name = '{{ var("masked_payee_label", "Private individual") }}'
    )
