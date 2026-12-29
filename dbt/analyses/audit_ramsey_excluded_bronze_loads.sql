-- RC-04 companion audit (analysis, not a test): Ramsey bronze loads excluded from reconciliation.
-- Run with: dbt compile --select audit_ramsey_excluded_bronze_loads, then run the compiled SQL (read-only).
-- One row per (fiscal_year, _dlt_load_id) with its status:
--   selected_complete    : latest complete load of the FY; used by reconcile_ramsey_bronze_silver_gold
--   superseded_complete  : older complete load of the FY; excluded
--   sample_or_partial    : is_complete_fy_load false or NULL; excluded (ignored sample loads)
--   fallback_fy          : FY with no complete load; silver keeps the latest row per primary_key
-- Reports row counts and signed numeric sums so excluded loads can be reviewed without affecting the test.

with bronze as (
    select
        cast(b.primary_key as text) as source_row_ref,
        cast(b._dlt_load_id as text) as dlt_load_id,
        cast(b.ingested_at as timestamptz) as ingested_at,
        {{ bronze_is_complete_fy_load('b.') }} as is_complete_fy_load,
        case
            when trim(cast(b.fiscal_year as text)) ~ '^[0-9]{4}$'
                then cast(trim(cast(b.fiscal_year as text)) as integer)
        end as fiscal_year,
        cast({{ ml_parse_amount('b.amount') }} as numeric) as amount
    from {{ source('bronze', 'ramsey_expenditures') }} as b
),

loads as (
    select
        fiscal_year,
        dlt_load_id,
        bool_or(is_complete_fy_load) as is_complete_fy_load,
        min(ingested_at) as first_ingested_at,
        max(ingested_at) as last_ingested_at,
        count(*) as load_rows,
        coalesce(sum(amount), 0) as load_amount
    from bronze
    group by fiscal_year, dlt_load_id
),

complete_rank as (
    select
        fiscal_year,
        dlt_load_id,
        row_number() over (
            partition by fiscal_year
            order by last_ingested_at desc, dlt_load_id desc
        ) as load_rank
    from loads
    where is_complete_fy_load
),

fy_has_complete as (
    select distinct fiscal_year
    from complete_rank
)

select
    l.fiscal_year,
    l.dlt_load_id,
    l.is_complete_fy_load,
    l.first_ingested_at,
    l.last_ingested_at,
    l.load_rows,
    l.load_amount,
    case
        when f.fiscal_year is null then 'fallback_fy'
        when not l.is_complete_fy_load then 'sample_or_partial'
        when r.load_rank = 1 then 'selected_complete'
        else 'superseded_complete'
    end as load_status
from loads as l
left join complete_rank as r
    on
        l.dlt_load_id = r.dlt_load_id
        and r.fiscal_year is not distinct from l.fiscal_year
left join fy_has_complete as f
    on f.fiscal_year is not distinct from l.fiscal_year
order by l.fiscal_year, l.last_ingested_at, l.dlt_load_id
