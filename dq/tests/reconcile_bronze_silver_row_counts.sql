-- RECONCILE bronze -> silver ROW COUNTS per source document (source file / entity / period
-- come from silver.source_document, joined for readability). HARD FAIL.
--
-- Rule: for every source_document_id,
--     bronze_rows = silver_rows + rejected_rows
-- Tolerance: 0 rows (exact). Every drop must be recorded in silver.transaction_reject with an
-- allowed reject_reason (see schema.yml accepted_values and README "Allowed drops").
--
-- Fails when:
--   * silver + rejects <> bronze                       (lost or invented rows)
--   * a bronze row is in BOTH silver and rejects        (double counted)
--   * a silver/reject row has no bronze row             (orphan)
--
-- Bronze input: union of all stg_bronze__*_rows models (uniform contract, latest load only).

{% set bronze_models = ['stg_bronze__ramsey_rows'] %}   {# TODO: add county #2 staging model #}

with bronze as (
    {% for m in bronze_models %}
    select source_document_id, source_row_ref from {{ ref(m) }}
    {{ "union all" if not loop.last }}
    {% endfor %}
),
b as (
    select source_document_id, count(*) as bronze_rows, count(distinct source_row_ref) as bronze_distinct_rows
    from bronze group by source_document_id
),
s as (
    select source_document_id, count(*) as silver_rows
    from {{ ref('transaction') }} group by source_document_id
),
r as (
    select source_document_id, count(*) as rejected_rows
    from {{ ref('transaction_reject') }} group by source_document_id
),
overlap as (
    select t.source_document_id, count(*) as in_silver_and_reject
    from {{ ref('transaction') }} t
    join {{ ref('transaction_reject') }} x using (source_document_id, source_row_ref)
    group by t.source_document_id
),
orphans as (
    select x.source_document_id, count(*) as orphan_rows
    from (
        select source_document_id, source_row_ref from {{ ref('transaction') }}
        union all
        select source_document_id, source_row_ref from {{ ref('transaction_reject') }}
    ) x
    left join bronze b using (source_document_id, source_row_ref)
    where b.source_row_ref is null
    group by x.source_document_id
),
docs as (
    select source_document_id from b
    union select source_document_id from s
    union select source_document_id from r
)
select
    d.source_document_id,
    sd.government_unit_id,
    sd.period_start,
    sd.period_end,
    coalesce(b.bronze_rows, 0)   as bronze_rows,
    coalesce(s.silver_rows, 0)   as silver_rows,
    coalesce(r.rejected_rows, 0) as rejected_rows,
    coalesce(b.bronze_rows, 0) - coalesce(s.silver_rows, 0) - coalesce(r.rejected_rows, 0) as unexplained_row_diff,
    coalesce(o.in_silver_and_reject, 0) as in_silver_and_reject,
    coalesce(orphans.orphan_rows, 0)    as orphan_rows
from docs d
left join b using (source_document_id)
left join s using (source_document_id)
left join r using (source_document_id)
left join overlap o using (source_document_id)
left join orphans using (source_document_id)
left join {{ ref('source_document') }} sd using (source_document_id)
where coalesce(b.bronze_rows, 0) <> coalesce(s.silver_rows, 0) + coalesce(r.rejected_rows, 0)
   or coalesce(b.bronze_distinct_rows, 0) <> coalesce(b.bronze_rows, 0)   -- duplicate source_row_ref within a load
   or coalesce(o.in_silver_and_reject, 0) > 0
   or coalesce(orphans.orphan_rows, 0) > 0
