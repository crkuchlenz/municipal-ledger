-- RC-04 sanity check: unparseable amounts and dates.
-- HARD FAIL: a bronze value that is present but could not be parsed into silver (amount or payment_date),
-- or a silver row with a NULL amount or transaction_date. Rows are never dropped for this; they must be fixed
-- upstream or explicitly accepted by Charles.
-- Bronze side: only rows of the loads that silver selected (latest complete load per FY, or the fallback rows).
{%- set bronze_cols = adapter.get_columns_in_relation(source('bronze', 'ramsey_expenditures'))
    | map(attribute='name') | map('lower') | list %}

with bronze as (
    select
        cast(b.primary_key as text) as source_row_ref,
        cast(b._dlt_load_id as text) as dlt_load_id,
        nullif(trim(cast(b.amount as text)), '') as amount_text,
        nullif(trim(cast(b.payment_date as text)), '') as date_text,
        {{ ml_parse_amount('b.amount') }} as amount_parsed,
        {{ ml_parse_date('b.payment_date') }} as date_parsed
    from {{ source('bronze', 'ramsey_expenditures') }} as b
),

selected as (
    select
        s.transaction_id,
        s.source_row_ref,
        s.dlt_load_id,
        s.amount,
        s.transaction_date
    from {{ ref('transaction') }} as s
    where s.source_system = 'ramsey_socrata_expenditures'
)

select
    'bronze_unparseable' as problem,
    s.transaction_id,
    b.amount_text,
    b.date_text
from selected as s
inner join bronze as b
    on
        s.source_row_ref = b.source_row_ref
        and s.dlt_load_id = b.dlt_load_id
where
    (b.amount_text is not null and b.amount_parsed is null)
    or (b.date_text is not null and b.date_parsed is null)

union all

select
    'silver_null_amount_or_date' as problem,
    s.transaction_id,
    cast(s.amount as text) as amount_text,
    cast(s.transaction_date as text) as date_text
from selected as s
where
    s.amount is null
    or s.transaction_date is null
