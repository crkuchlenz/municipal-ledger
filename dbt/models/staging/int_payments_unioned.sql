-- Union of all county staging models into one common contract.
-- Add each new county staging model to staging_models below.

{{ config(materialized='view') }}

{# add 'stg_county2__payments' once county #2 is chosen and enabled #}
{% set staging_models = ['stg_ramsey__payments'] %}

with unioned as (
    {% for m in staging_models %}
        select
            s.government_unit_id,
            s.source_system,
            s.source_document_id,
            s.dlt_load_id,
            s.ingested_at,
            s.is_complete_fy_load,
            s.source_row_ref,
            s.payment_date,
            s.fiscal_year,
            s.fiscal_period,
            s.check_number,
            s.payment_method,
            s.payment_status,
            s.payee_raw,
            s.payee_source_id,
            s.payee_source_class,
            s.payee_address,
            s.fund_code,
            s.fund_name,
            s.department_code,
            s.department_name,
            s.account_code,
            s.account_name,
            s.amount,
            s.description,
            s.invoice_number,
            s.transaction_type,
            s.payroll_component
        from {{ ref(m) }} as s
        {{ "union all" if not loop.last }}
    {% endfor %}
)

select
    u.government_unit_id,
    u.source_system,
    u.source_document_id,
    u.dlt_load_id,
    u.ingested_at,
    u.is_complete_fy_load,
    u.source_row_ref,
    u.payment_date,
    u.fiscal_year,
    u.fiscal_period,
    u.check_number,
    u.payment_method,
    u.payment_status,
    u.payee_raw,
    u.payee_source_id,
    u.payee_source_class,
    u.payee_address,
    u.fund_code,
    u.fund_name,
    u.department_code,
    u.department_name,
    u.account_code,
    u.account_name,
    u.amount,
    u.description,
    u.invoice_number,
    u.transaction_type,
    u.payroll_component,
    {{ ml_normalize_name('u.payee_raw') }} as payee_normalized,
    -- Raw record hash: content of the source row (not lineage), used for cross-load dedupe.
    {{ ml_surrogate_key([
        'u.government_unit_id', 'u.source_system', 'u.payment_date', 'u.check_number',
        'u.payee_raw', 'u.amount', 'u.fund_code', 'u.department_code', 'u.account_code',
        'u.description', 'u.invoice_number'
    ]) }} as record_hash
from unioned as u
