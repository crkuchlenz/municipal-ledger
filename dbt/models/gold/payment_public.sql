-- DEPRECATED alias of gold.transaction_public, kept so ML API keeps working during the rename.
-- Drop once ML API reads gold.transaction_public.

{{ config(materialized='view') }}

select
    transaction_id,
    government_unit_id,
    government_unit_name,
    government_unit_type,
    transaction_type,
    payroll_component,
    transaction_date,
    fiscal_year,
    fiscal_period,
    payee_name,
    payee_type,
    is_masked,
    payee_id,
    payee_alias_id,
    payee_address,
    amount,
    currency,
    fund_code,
    fund_name,
    department_code,
    department_name,
    account_code,
    account_name,
    ucoa_code,
    check_number,
    payment_method,
    description,
    is_sensitive_context,
    invoice_number,
    source_channel,
    source_document_id,
    source_url,
    dq_flags
from {{ ref('transaction_public') }}
