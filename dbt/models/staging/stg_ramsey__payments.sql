-- Staging for Ramsey County expenditures (bronze.ramsey_expenditures, Socrata 4htu-nawa).
-- Maps Ramsey's raw columns to the common staging contract shared by every county.
-- Contract columns (every staging model outputs these, same names/types):
--   government_unit_id, source_system, source_document_id, dlt_load_id, ingested_at,
--   source_row_ref, payment_date, fiscal_year, fiscal_period, check_number, payment_method, payment_status,
--   payee_raw, payee_source_id, payee_source_class, payee_address,
--   fund_code, fund_name, department_code, department_name, account_code, account_name,
--   amount, description, invoice_number, transaction_type, payroll_component

with src as (
    select * from {{ source('bronze', 'ramsey_expenditures') }}
),

typed as (
    select
        src.*,
        trim(cast(src.payment_method as text)) as method_clean,
        upper(trim(cast(src.account_name as text))) as acct
    from src
),

pcm as (
    select
        source_system,
        upper(trim(account_name)) as acct,
        min(payroll_component) as payroll_component
    from {{ ref('payroll_account_component_map') }}
    group by 1, 2
)

select
    'mn-ramsey-county' as government_unit_id,
    'ramsey_socrata_expenditures' as source_system,
    cast(typed.source_document_id as text) as source_document_id,
    cast(typed._dlt_load_id as text) as dlt_load_id,
    cast(typed.ingested_at as timestamptz) as ingested_at,
    {%- set src_relation = source('bronze', 'ramsey_expenditures') %}
    {%- set src_cols = adapter.get_columns_in_relation(src_relation) | map(attribute='name') | map('lower') | list %}
    {%- if 'is_complete_fy_load' in src_cols %}
        coalesce(cast(typed.is_complete_fy_load as boolean), false) as is_complete_fy_load,  -- whole-FY loads only
    {%- else %}
        false as is_complete_fy_load,  -- bronze sample lacks the column (scratch DB): treat as not a complete FY load
    {%- endif %}
    cast(typed.primary_key as text) as source_row_ref,

    {{ ml_parse_date('typed.payment_date') }} as payment_date,   -- source: '2026-12-31T00:00:00.000'
    case
        when trim(cast(typed.fiscal_year as text)) ~ '^[0-9]{4}$'
            then cast(trim(cast(typed.fiscal_year as text)) as integer)
    end as fiscal_year,
    case
        when trim(cast(typed.fiscal_period as text)) ~ '^[0-9]+(\.0+)?$'
            then cast(split_part(trim(cast(typed.fiscal_period as text)), '.', 1) as integer)
    end as fiscal_period,
    nullif(trim(cast(typed.payment_number as text)), '') as check_number,
    nullif(typed.method_clean, '') as payment_method,  -- Check, EFT/ACH, Procurement Card, Payroll, Journal Entry, Wire
    nullif(trim(cast(typed.payment_status as text)), '') as payment_status,

    nullif(trim(cast(typed.supplier_name as text)), '') as payee_raw,
    nullif(trim(cast(typed.supplier_id as text)), '') as payee_source_id,
    nullif(trim(cast(typed.supplier_classification as text)), '') as payee_source_class,
    cast(null as text) as payee_address,   -- Ramsey publishes no payee address

    nullif(trim(cast(typed.fund_code as text)), '') as fund_code,
    nullif(trim(cast(typed.fund_name as text)), '') as fund_name,
    nullif(trim(cast(typed.department_code as text)), '') as department_code,
    nullif(trim(cast(typed.department_name as text)), '') as department_name,
    nullif(trim(cast(typed.account_code as text)), '') as account_code,
    nullif(trim(cast(typed.account_name as text)), '') as account_name,

    {{ ml_parse_amount('typed.amount') }} as amount,
    nullif(trim(cast(typed.description as text)), '') as description,
    nullif(trim(cast(typed.invoice_id as text)), '') as invoice_number,  -- empty in the 5,000-row sample

    -- transaction_type: payment | payroll | journal_entry | transfer | refund | other.
    -- Ramsey marks payroll and journal entries in payment_method. It has no explicit refund/transfer
    -- flag, so negative amounts stay 'payment' (flagged negative_amount) rather than guessed as refunds.
    case
        when typed.method_clean = 'Journal Entry' then 'journal_entry'
        when typed.method_clean = 'Payroll' then 'payroll'
        when typed.method_clean is null then 'other'
        else 'payment'
    end as transaction_type,

    -- payroll_component: gross | deduction | benefit | employer_contribution | net | unknown.
    -- Ramsey payroll rows carry no employee names (supplier = 'Payroll') and no component flag,
    -- but account_name separates salary lines from employer-paid benefit costs.
    -- payroll_component: gross | deduction | benefit | employer_contribution | net | unknown.
    -- Ramsey payroll rows carry no employee names (supplier = 'Payroll') and no component flag,
    -- but account_name separates salary lines from employer-paid benefit costs.
    -- Round 5: accounts still unknown after that are looked up in DQ's seed
    -- seeds/dq/payroll_account_component_map.csv (join on source_system + account_name).
    -- A map value of 'unknown' (or no map row) stays 'unknown' and fails closed to masked.
    case
        when typed.method_clean <> 'Payroll' then null
        when
            typed.acct in (
                'SALARIES PERMANENT', 'SALARIES TEMPORARY', 'SALARIES OVERTIME', 'INTERMITTENT SALARIES',
                'ELECTION JUDGE SALARIES', 'SALARY DIFFERENTIALS & PREMIUM PAY',
                'TRANSPORTATION ALLOWANCE', 'CELL PHONE ALLOWANCE', 'UNIFORMS & CLOTHING ALLOWANCE'
            )
            then 'gross'
        when typed.acct in ('PERA', 'FICA - OASDI', 'FICA - HI', 'PAID FAMILY AND MEDICAL LEAVE')
            then 'employer_contribution'
        when pcm.payroll_component in ('gross', 'deduction', 'benefit', 'employer_contribution', 'net')
            then pcm.payroll_component
        else 'unknown'
    end as payroll_component

from typed
left join pcm
    on
        pcm.source_system = 'ramsey_socrata_expenditures'
        and typed.acct = pcm.acct
