-- HARD FAIL: gold.transaction_public must carry all API indexes after every build (lead, Dec 14 2026).
-- Returns one row per missing index. The trigram index is required only when pg_trgm is installed.
with expected (index_name) as (
    values
        ('gold_tp_keyset_idx'), ('gold_tp_type_keyset_idx'), ('gold_tp_fy_keyset_idx'),
        ('gold_tp_unit_keyset_idx'), ('gold_tp_amount_idx')
    union all
    select 'gold_tp_payee_name_trgm_idx'
    where exists (
        select 1 from pg_extension
        where extname = 'pg_trgm'
    )
),

actual as (
    select i.relname as index_name
    from pg_index as x
    inner join pg_class as i on x.indexrelid = i.oid
    where x.indrelid = to_regclass('{{ ref('transaction_public') }}')
)

select e.index_name as missing_index
from expected as e
left join actual as a on e.index_name = a.index_name
where a.index_name is null
