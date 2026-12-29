-- Kept source lines (silver load rule applied in int_fy_load_selected) plus dimension keys.
-- Adds record_id (shared by silver.transaction and gold).

{{ config(materialized='view') }}

with deduped as (
    select
        f.government_unit_id,
        f.source_system,
        f.source_document_id,
        f.dlt_load_id,
        f.ingested_at,
        f.is_complete_fy_load,
        f.source_row_ref,
        f.payment_date,
        f.fiscal_year,
        f.fiscal_period,
        f.check_number,
        f.payment_method,
        f.payment_status,
        f.payee_raw,
        f.payee_source_id,
        f.payee_source_class,
        f.payee_address,
        f.fund_code,
        f.fund_name,
        f.department_code,
        f.department_name,
        f.account_code,
        f.account_name,
        f.amount,
        f.description,
        f.invoice_number,
        f.transaction_type,
        f.payroll_component,
        f.payee_normalized,
        f.record_hash,
        f.fy_load_complete
    from {{ ref('int_fy_load_selected') }} as f
)

select
    {{ ml_surrogate_key(['d.government_unit_id', 'd.source_document_id', 'd.source_row_ref']) }} as record_id,
    d.government_unit_id,
    d.source_system,
    d.source_document_id,
    d.dlt_load_id,
    d.ingested_at,
    d.is_complete_fy_load,
    d.source_row_ref,
    d.payment_date,
    d.fiscal_year,
    d.fiscal_period,
    d.check_number,
    d.payment_method,
    d.payment_status,
    d.payee_raw,
    d.payee_source_id,
    d.payee_source_class,
    d.payee_address,
    d.fund_code,
    d.fund_name,
    d.department_code,
    d.department_name,
    d.account_code,
    d.account_name,
    d.amount,
    d.description,
    d.invoice_number,
    d.transaction_type,
    d.payroll_component,
    d.payee_normalized,
    d.record_hash,
    d.fy_load_complete,
    a.payee_alias_id,
    a.payee_id,
    f.fund_id,
    dp.department_id,
    ac.account_id
from deduped as d
left join {{ ref('payee_alias') }} as a
    on
        d.government_unit_id = a.government_unit_id
        and d.payee_raw = a.payee_raw
left join {{ ref('fund') }} as f
    on
        d.government_unit_id = f.government_unit_id
        and f.source_code is not distinct from d.fund_code
        and f.name is not distinct from coalesce(d.fund_name, d.fund_code)
left join {{ ref('department') }} as dp
    on
        d.government_unit_id = dp.government_unit_id
        and dp.source_code is not distinct from d.department_code
        and dp.name is not distinct from coalesce(d.department_name, d.department_code)
left join {{ ref('account') }} as ac
    on
        d.government_unit_id = ac.government_unit_id
        and ac.source_code is not distinct from d.account_code
        and ac.name is not distinct from coalesce(d.account_name, d.account_code)
