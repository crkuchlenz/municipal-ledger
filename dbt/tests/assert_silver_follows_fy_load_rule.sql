-- Silver load rule (Ingestion README, "Load strategy"):
-- for each FY with a complete load, silver.transaction holds exactly the rows of that FY's latest
-- complete load; for an FY without one, fy_load_complete is false.
with loads as (
    select
        fiscal_year,
        _dlt_load_id,
        max(ingested_at) as ing
    from {{ source('bronze', 'ramsey_expenditures') }}
    where {{ bronze_is_complete_fy_load() }}
    group by 1, 2
),

latest as (
    select
        *,
        row_number() over (partition by fiscal_year order by ing desc, _dlt_load_id desc) as rn
    from loads
),

expected as (
    select
        b.fiscal_year::integer as fiscal_year,
        count(*) as n
    from {{ source('bronze', 'ramsey_expenditures') }} as b
    inner join latest as l on b.fiscal_year = l.fiscal_year and b._dlt_load_id = l._dlt_load_id and l.rn = 1
    group by 1
),

actual as (
    select
        fiscal_year,
        count(*) as n,
        bool_and(fy_load_complete) as complete
    from {{ ref('transaction') }}
    where source_system = 'ramsey_socrata_expenditures'
    group by 1
)

select
    e.n as expected_rows,
    a.n as silver_rows,
    a.complete,
    coalesce(e.fiscal_year, a.fiscal_year) as fiscal_year
from expected as e
full join actual as a on e.fiscal_year = a.fiscal_year
-- Fallback FYs (no complete load, e.fiscal_year is null) have no expected complete-load count;
-- they only must be flagged fy_load_complete = false.
where
    (e.fiscal_year is not null and (e.n is distinct from a.n or a.complete is not true))
    or (e.fiscal_year is null and a.fiscal_year is not null and a.complete is not false)
    or (a.fiscal_year is null)
