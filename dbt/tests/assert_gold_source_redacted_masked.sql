-- DQ rule (Dec 13 2026): source-redacted payee labels ("...(redacted") are always masked,
-- even when the source tags them Government or Non-Profit.
select
    g.transaction_id,
    t.payee_raw
from {{ ref('transaction_public') }} as g
inner join {{ ref('transaction') }} as t on g.transaction_id = t.transaction_id
where
    t.payee_raw ~* 'redacted'
    and (g.is_masked is not true or g.payee_id is not null or g.payee_alias_id is not null)
