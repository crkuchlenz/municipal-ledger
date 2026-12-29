-- RC-04: exact zero-tolerance reconciliation for Ramsey, per fiscal year.
-- selected bronze load -> silver.transaction -> gold.transaction_public.
--
-- Selected bronze load (same rule as silver.int_fy_load_selected):
--   * FY with at least one complete load (is_complete_fy_load = true): the rows of that FY's latest complete
--     load, ordered by ingested_at, then _dlt_load_id.
--   * FY with no complete load (fallback): the latest row per primary_key across all loads of that FY.
-- Superseded complete loads and sample / partial loads (is_complete_fy_load false or NULL) are excluded here
-- and reported separately by dbt/analyses/audit_ramsey_excluded_bronze_loads.sql.
--
-- Fails (returns rows) when, for any fiscal year:
--   * row counts differ between selected bronze, silver and gold
--   * signed numeric sums of amount differ (exact; no tolerance)
--   * the count of NULL amounts differs
--   * a selected bronze row is missing from silver, appears more than once, or silver has a row that is not
--     in the selected bronze rows (matched on source_row_ref + dlt_load_id)
--   * a silver row is missing from gold or gold has a row not in silver (matched on transaction_id)
--   * gold amount differs from silver amount for the same transaction_id
-- Replaces the older DQ reconciliation that allowed rejected rows and a $0.01 tolerance.
-- Incomplete fiscal years are also flagged by warn_fy_load_incomplete (warn); export must block on them (RC-06).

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

complete_loads as (
    select
        fiscal_year,
        dlt_load_id,
        max(ingested_at) as load_ingested_at
    from bronze
    where is_complete_fy_load
    group by fiscal_year, dlt_load_id
),

latest_complete as (
    select
        fiscal_year,
        dlt_load_id
    from (
        select
            c.*,
            row_number() over (
                partition by c.fiscal_year
                order by c.load_ingested_at desc, c.dlt_load_id desc
            ) as load_rank
        from complete_loads as c
    ) as ranked
    where load_rank = 1
),

fy_has_complete as (
    select distinct fiscal_year
    from latest_complete
),

selected_complete as (
    select
        b.fiscal_year,
        b.source_row_ref,
        b.dlt_load_id,
        b.amount
    from bronze as b
    inner join latest_complete as l
        on
            b.dlt_load_id = l.dlt_load_id
            and l.fiscal_year is not distinct from b.fiscal_year
),

selected_fallback as (
    select
        fiscal_year,
        source_row_ref,
        dlt_load_id,
        amount
    from (
        select
            b.*,
            row_number() over (
                partition by b.fiscal_year, b.source_row_ref
                order by b.ingested_at desc, b.dlt_load_id desc
            ) as row_rank
        from bronze as b
        where not exists (
            select 1
            from fy_has_complete as f
            where f.fiscal_year is not distinct from b.fiscal_year
        )
    ) as ranked
    where row_rank = 1
),

selected as (
    select * from selected_complete
    union all
    select * from selected_fallback
),

silver as (
    select
        t.transaction_id,
        t.fiscal_year,
        t.source_row_ref,
        t.dlt_load_id,
        cast(t.amount as numeric) as amount
    from {{ ref('transaction') }} as t
    where t.source_system = 'ramsey_socrata_expenditures'
),

gold as (
    select
        g.transaction_id,
        g.fiscal_year,
        cast(g.amount as numeric) as amount
    from {{ ref('transaction_public') }} as g
    inner join {{ ref('transaction') }} as t
        on g.transaction_id = t.transaction_id
    where t.source_system = 'ramsey_socrata_expenditures'
),

bronze_fy as (
    select
        fiscal_year,
        count(*) as n_rows,
        coalesce(sum(amount), 0) as amount_sum,
        count(*) filter (where amount is null) as n_null_amount
    from selected
    group by fiscal_year
),

silver_fy as (
    select
        fiscal_year,
        count(*) as n_rows,
        coalesce(sum(amount), 0) as amount_sum,
        count(*) filter (where amount is null) as n_null_amount
    from silver
    group by fiscal_year
),

gold_fy as (
    select
        fiscal_year,
        count(*) as n_rows,
        coalesce(sum(amount), 0) as amount_sum,
        count(*) filter (where amount is null) as n_null_amount
    from gold
    group by fiscal_year
),

fy_keys as (
    select fiscal_year from bronze_fy
    union
    select fiscal_year from silver_fy
    union
    select fiscal_year from gold_fy
),

fy_totals as (
    select
        k.fiscal_year,
        'fy_totals_differ' as problem,
        b.n_rows as bronze_rows,
        s.n_rows as silver_rows,
        g.n_rows as gold_rows,
        b.amount_sum as bronze_amount,
        s.amount_sum as silver_amount,
        g.amount_sum as gold_amount
    from fy_keys as k
    left join bronze_fy as b on b.fiscal_year is not distinct from k.fiscal_year
    left join silver_fy as s on s.fiscal_year is not distinct from k.fiscal_year
    left join gold_fy as g on g.fiscal_year is not distinct from k.fiscal_year
    where
        b.n_rows is distinct from s.n_rows
        or s.n_rows is distinct from g.n_rows
        or b.amount_sum is distinct from s.amount_sum
        or s.amount_sum is distinct from g.amount_sum
        or b.n_null_amount is distinct from s.n_null_amount
        or s.n_null_amount is distinct from g.n_null_amount
),

selected_by_row as (
    select
        fiscal_year,
        source_row_ref,
        dlt_load_id,
        count(*) as n,
        sum(amount) as amount_sum
    from selected
    group by fiscal_year, source_row_ref, dlt_load_id
),

silver_by_row as (
    select
        fiscal_year,
        source_row_ref,
        dlt_load_id,
        count(*) as n,
        sum(amount) as amount_sum
    from silver
    group by fiscal_year, source_row_ref, dlt_load_id
),

bronze_silver_keys as (
    select
        source_row_ref,
        dlt_load_id
    from selected
    union
    select
        source_row_ref,
        dlt_load_id
    from silver
),

bronze_to_silver as (
    select
        coalesce(b.fiscal_year, s.fiscal_year) as fiscal_year,
        case
            when s.source_row_ref is null then 'selected_bronze_row_missing_from_silver'
            when b.source_row_ref is null then 'silver_row_not_in_selected_bronze'
            when b.n > 1 or s.n > 1 then 'duplicate_selected_row'
            else 'bronze_silver_amount_differs'
        end as problem,
        coalesce(b.n, 0) as bronze_rows,
        coalesce(s.n, 0) as silver_rows,
        cast(null as bigint) as gold_rows,
        b.amount_sum as bronze_amount,
        s.amount_sum as silver_amount,
        cast(null as numeric) as gold_amount
    from bronze_silver_keys as k
    left join selected_by_row as b
        on
            b.source_row_ref is not distinct from k.source_row_ref
            and b.dlt_load_id is not distinct from k.dlt_load_id
    left join silver_by_row as s
        on
            s.source_row_ref is not distinct from k.source_row_ref
            and s.dlt_load_id is not distinct from k.dlt_load_id
    where
        b.source_row_ref is null
        or s.source_row_ref is null
        or b.n > 1
        or s.n > 1
        or b.amount_sum is distinct from s.amount_sum
),

gold_all as (
    select
        g.transaction_id,
        g.amount
    from {{ ref('transaction_public') }} as g
),

silver_gold_keys as (
    select transaction_id from silver
    union
    select transaction_id from gold_all
),

silver_to_gold as (
    select
        s.fiscal_year,
        case
            when g.transaction_id is null then 'silver_row_missing_from_gold'
            when s.transaction_id is null then 'gold_row_not_in_silver'
            else 'silver_gold_amount_differs'
        end as problem,
        cast(null as bigint) as bronze_rows,
        case when s.transaction_id is null then 0 else 1 end as silver_rows,
        case when g.transaction_id is null then 0 else 1 end as gold_rows,
        cast(null as numeric) as bronze_amount,
        s.amount as silver_amount,
        g.amount as gold_amount
    from silver_gold_keys as k
    left join silver as s on k.transaction_id = s.transaction_id
    left join gold_all as g on k.transaction_id = g.transaction_id
    where
        s.transaction_id is null
        or g.transaction_id is null
        or s.amount is distinct from g.amount
)

select * from fy_totals
union all
select * from bronze_to_silver
union all
select * from silver_to_gold
