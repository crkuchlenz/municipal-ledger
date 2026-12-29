-- Per source document (and government unit): gold.transaction_public must have the same row count,
-- the same sum(amount) (null amounts treated as 0) and the same count of null amounts as silver.transaction.
with s as (
    select
        government_unit_id,
        source_document_id,
        count(*) as n,
        coalesce(sum(amount), 0) as amt,
        count(*) filter (where amount is null) as n_null
    from {{ ref('transaction') }}
    group by 1, 2
),

g as (
    select
        government_unit_id,
        source_document_id,
        count(*) as n,
        coalesce(sum(amount), 0) as amt,
        count(*) filter (where amount is null) as n_null
    from {{ ref('transaction_public') }}
    group by 1, 2
)

select
    s.n as silver_rows,
    g.n as gold_rows,
    s.amt as silver_amount,
    g.amt as gold_amount,
    coalesce(s.government_unit_id, g.government_unit_id) as government_unit_id,
    coalesce(s.source_document_id, g.source_document_id) as source_document_id
from s
full outer join g
    on
        s.government_unit_id = g.government_unit_id
        and s.source_document_id = g.source_document_id
where
    s.n is distinct from g.n
    or s.amt is distinct from g.amt
    or s.n_null is distinct from g.n_null
