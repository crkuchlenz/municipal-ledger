-- RECONCILE bronze -> silver AMOUNT TOTALS per source document. HARD FAIL.
--
-- Rule: for every source_document_id,
--     sum(bronze.amount_parsed) = sum(silver.amount) + sum(reject.amount_parsed)
-- Tolerance: var dq_recon_amount_tolerance, default 0.01 (one cent per document, for rounding).
--
-- Known limitation: bronze rows whose amount could not be parsed contribute NULL (ignored by sum).
-- Those rows are counted as bronze_unparsed_amount_rows; any such row fails the test unless it was
-- rejected with reason 'unparseable_amount' AND the source document's printed total is checked
-- separately (see reconcile_document_printed_totals.sql).

{% set bronze_models = ['stg_bronze__ramsey_rows'] %}   {# TODO: add county #2 staging model #}
{% set tol = var('dq_recon_amount_tolerance', 0.01) %}

with bronze as (
    {% for m in bronze_models %}
    select source_document_id, source_row_ref, amount_parsed from {{ ref(m) }}
    {{ "union all" if not loop.last }}
    {% endfor %}
),
b as (
    select source_document_id,
           coalesce(sum(amount_parsed), 0) as bronze_total,
           count(*) filter (where amount_parsed is null) as bronze_unparsed_amount_rows
    from bronze group by source_document_id
),
s as (
    select source_document_id, coalesce(sum(amount), 0) as silver_total
    from {{ ref('transaction') }} group by source_document_id
),
r as (
    select source_document_id,
           coalesce(sum(amount_parsed), 0) as rejected_total,
           count(*) filter (where amount_parsed is null and reject_reason <> 'unparseable_amount') as reject_unparsed_wrong_reason
    from {{ ref('transaction_reject') }} group by source_document_id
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
    coalesce(b.bronze_total, 0)   as bronze_total,
    coalesce(s.silver_total, 0)   as silver_total,
    coalesce(r.rejected_total, 0) as rejected_total,
    coalesce(b.bronze_total, 0) - coalesce(s.silver_total, 0) - coalesce(r.rejected_total, 0) as unexplained_amount_diff,
    coalesce(b.bronze_unparsed_amount_rows, 0) as bronze_unparsed_amount_rows,
    coalesce(r.reject_unparsed_wrong_reason, 0) as reject_unparsed_wrong_reason
from docs d
left join b using (source_document_id)
left join s using (source_document_id)
left join r using (source_document_id)
left join {{ ref('source_document') }} sd using (source_document_id)
where abs(coalesce(b.bronze_total, 0) - coalesce(s.silver_total, 0) - coalesce(r.rejected_total, 0)) > {{ tol }}
   or coalesce(b.bronze_unparsed_amount_rows, 0) > 0
   or coalesce(r.reject_unparsed_wrong_reason, 0) > 0
