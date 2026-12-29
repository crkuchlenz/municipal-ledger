-- PLACEHOLDER staging for the second PoC county (CSV export or PDF warrant list).
-- County not chosen yet. Keep the same output contract as stg_ramsey__payments.
-- PDF sources: source_row_ref should be page + line number so rows trace back to the document.
-- To enable: set enabled=true here and add 'stg_county2__payments' to staging_models in int_payments_unioned.

{{ config(enabled=false) }}

with src as (
    select * from {{ source('bronze', 'county2_payments') }}
)

select
    'mn-<county2>-county'                        as government_unit_id,
    'county2_<channel>'                          as source_system,
    cast(source_document_id as text)             as source_document_id,
    cast(_dlt_load_id as text)                   as dlt_load_id,
    cast(ingested_at as timestamptz)             as ingested_at,
    cast(_dlt_id as text)                        as source_row_ref,
    cast(null as date)                           as payment_date,
    cast(null as integer)                        as fiscal_year,
    cast(null as text)                           as check_number,
    cast(null as text)                           as payment_method,
    cast(null as text)                           as payment_status,
    cast(null as text)                           as payee_raw,
    cast(null as text)                           as payee_source_id,
    cast(null as text)                           as payee_source_class,
    cast(null as text)                           as payee_address,
    cast(null as text)                           as fund_code,
    cast(null as text)                           as fund_name,
    cast(null as text)                           as department_code,
    cast(null as text)                           as department_name,
    cast(null as text)                           as account_code,
    cast(null as text)                           as account_name,
    cast(null as numeric(14,2))                  as amount,
    cast(null as text)                           as description,
    cast(null as text)                           as invoice_number,
    'payment'                                    as transaction_type,    -- payment | payroll | journal_entry | transfer | refund | other
    cast(null as text)                           as payroll_component,   -- gross | deduction | benefit | employer_contribution | net | unknown
    cast(null as integer)                        as fiscal_period
from src
