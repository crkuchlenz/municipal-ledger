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
        trim(cast(payment_method as text))                   as method,
        upper(trim(cast(account_name as text)))              as acct
    from src
)

select
    'mn-ramsey-county'                                       as government_unit_id,
    'ramsey_socrata_expenditures'                            as source_system,
    cast(source_document_id as text)                         as source_document_id,
    cast(_dlt_load_id as text)                               as dlt_load_id,
    cast(ingested_at as timestamptz)                         as ingested_at,
    cast(primary_key as text)                                as source_row_ref,

    {{ ml_parse_date('payment_date') }}                      as payment_date,   -- source: '2026-12-31T00:00:00.000'
    case when trim(cast(fiscal_year as text)) ~ '^[0-9]{4}$'
         then trim(cast(fiscal_year as text))::integer end   as fiscal_year,
    case when trim(cast(fiscal_period as text)) ~ '^[0-9]+(\.0+)?$'
         then split_part(trim(cast(fiscal_period as text)), '.', 1)::integer end as fiscal_period,
    nullif(trim(cast(payment_number as text)), '')           as check_number,
    nullif(method, '')                                       as payment_method,  -- Check, EFT/ACH, Procurement Card, Payroll, Journal Entry, Wire
    nullif(trim(cast(payment_status as text)), '')           as payment_status,

    nullif(trim(cast(supplier_name as text)), '')            as payee_raw,
    nullif(trim(cast(supplier_id as text)), '')              as payee_source_id,
    nullif(trim(cast(supplier_classification as text)), '')  as payee_source_class,
    cast(null as text)                                       as payee_address,   -- Ramsey publishes no payee address

    nullif(trim(cast(fund_code as text)), '')                as fund_code,
    nullif(trim(cast(fund_name as text)), '')                as fund_name,
    nullif(trim(cast(department_code as text)), '')          as department_code,
    nullif(trim(cast(department_name as text)), '')          as department_name,
    nullif(trim(cast(account_code as text)), '')             as account_code,
    nullif(trim(cast(account_name as text)), '')             as account_name,

    {{ ml_parse_amount('amount') }}                          as amount,
    nullif(trim(cast(description as text)), '')              as description,
    nullif(trim(cast(invoice_id as text)), '')               as invoice_number,  -- empty in the 5,000-row sample

    -- transaction_type: payment | payroll | journal_entry | transfer | refund | other.
    -- Ramsey marks payroll and journal entries in payment_method. It has no explicit refund/transfer
    -- flag, so negative amounts stay 'payment' (flagged negative_amount) rather than guessed as refunds.
    case
        when method = 'Journal Entry' then 'journal_entry'
        when method = 'Payroll'       then 'payroll'
        when method is null           then 'other'
        else 'payment'
    end                                                      as transaction_type,

    -- payroll_component: gross | deduction | benefit | employer_contribution | net | unknown.
    -- Ramsey payroll rows carry no employee names (supplier = 'Payroll') and no component flag,
    -- but account_name separates salary lines from employer-paid benefit costs.
    case
        when method <> 'Payroll' then null
        when acct in ('SALARIES PERMANENT', 'SALARIES TEMPORARY', 'SALARIES OVERTIME', 'INTERMITTENT SALARIES',
                      'ELECTION JUDGE SALARIES', 'SALARY DIFFERENTIALS & PREMIUM PAY',
                      'TRANSPORTATION ALLOWANCE', 'CELL PHONE ALLOWANCE', 'UNIFORMS & CLOTHING ALLOWANCE')
            then 'gross'
        when acct in ('PERA', 'FICA - OASDI', 'FICA - HI', 'PAID FAMILY AND MEDICAL LEAVE')
            then 'employer_contribution'
        else 'unknown'
    end                                                      as payroll_component
from typed
