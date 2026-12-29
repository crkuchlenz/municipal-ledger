-- Hybrid rule (DQ-approved): description is ALWAYS NULL on sensitive-context rows,
-- even when the payee is shown. Also checks the flag matches silver.
select g.transaction_id
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
where
    (g.is_sensitive_context and g.description is not null)
    or g.is_sensitive_context is distinct from t.is_sensitive_context
