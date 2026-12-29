-- All staged source lines, filtered by the silver load rule (ML Ingestion README, "Load strategy").
-- Bronze is append-only. For each (government_unit_id, source_document_id, fiscal_year):
--   * if the FY has at least one complete load (is_complete_fy_load = true): keep ONLY the rows of that FY's
--     latest complete load (by ingested_at, then _dlt_load_id). Rows the source deleted drop out.
--     fy_load_complete = true. Sample / partial loads (is_complete_fy_load false or NULL) are ignored.
--   * otherwise (fallback): keep the latest row per primary_key (source_row_ref) and set fy_load_complete = false.
-- Adds record_id and dimension keys.

{{ config(materialized='table') }}

with loads as (
    select
        government_unit_id,
        source_document_id,
        fiscal_year,
        dlt_load_id,
        max(ingested_at) as load_ingested_at
    from {{ ref('int_payments_unioned') }}
    where is_complete_fy_load
    group by 1, 2, 3, 4
),

latest_complete as (
    select
        government_unit_id,
        source_document_id,
        fiscal_year,
        dlt_load_id
    from (
        select
            l.*,
            row_number() over (
                partition by l.government_unit_id, l.source_document_id, l.fiscal_year
                order by l.load_ingested_at desc, l.dlt_load_id desc
            ) as _lrn
        from loads as l
    ) as x
    where _lrn = 1
),

fy_has_complete as (
    select distinct
        government_unit_id,
        source_document_id,
        fiscal_year
    from latest_complete
),

from_complete as (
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
        u.payee_normalized,
        u.record_hash,
        true as fy_load_complete
    from {{ ref('int_payments_unioned') }} as u
    inner join latest_complete as c
        on
            u.government_unit_id = c.government_unit_id
            and u.source_document_id = c.source_document_id
            and c.fiscal_year is not distinct from u.fiscal_year
            and u.dlt_load_id = c.dlt_load_id
),

fallback as (
    select
        x.government_unit_id,
        x.source_system,
        x.source_document_id,
        x.dlt_load_id,
        x.ingested_at,
        x.is_complete_fy_load,
        x.source_row_ref,
        x.payment_date,
        x.fiscal_year,
        x.fiscal_period,
        x.check_number,
        x.payment_method,
        x.payment_status,
        x.payee_raw,
        x.payee_source_id,
        x.payee_source_class,
        x.payee_address,
        x.fund_code,
        x.fund_name,
        x.department_code,
        x.department_name,
        x.account_code,
        x.account_name,
        x.amount,
        x.description,
        x.invoice_number,
        x.transaction_type,
        x.payroll_component,
        x.payee_normalized,
        x.record_hash,
        x.fy_load_complete
    from (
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
            u.payee_normalized,
            u.record_hash,
            false as fy_load_complete,
            row_number() over (
                partition by u.government_unit_id, u.source_document_id, u.source_row_ref
                order by u.ingested_at desc, u.dlt_load_id desc
            ) as _rn
        from {{ ref('int_payments_unioned') }} as u
        where not exists (
            select 1 from fy_has_complete as f
            where
                f.government_unit_id = u.government_unit_id
                and f.source_document_id = u.source_document_id
                and f.fiscal_year is not distinct from u.fiscal_year
        )
    ) as x
    where x._rn = 1
),

deduped as (
    select
        c.government_unit_id,
        c.source_system,
        c.source_document_id,
        c.dlt_load_id,
        c.ingested_at,
        c.is_complete_fy_load,
        c.source_row_ref,
        c.payment_date,
        c.fiscal_year,
        c.fiscal_period,
        c.check_number,
        c.payment_method,
        c.payment_status,
        c.payee_raw,
        c.payee_source_id,
        c.payee_source_class,
        c.payee_address,
        c.fund_code,
        c.fund_name,
        c.department_code,
        c.department_name,
        c.account_code,
        c.account_name,
        c.amount,
        c.description,
        c.invoice_number,
        c.transaction_type,
        c.payroll_component,
        c.payee_normalized,
        c.record_hash,
        c.fy_load_complete
    from from_complete as c
    union all
    select
        government_unit_id,
        source_system,
        source_document_id,
        dlt_load_id,
        ingested_at,
        is_complete_fy_load,
        source_row_ref,
        payment_date,
        fiscal_year,
        fiscal_period,
        check_number,
        payment_method,
        payment_status,
        payee_raw,
        payee_source_id,
        payee_source_class,
        payee_address,
        fund_code,
        fund_name,
        department_code,
        department_name,
        account_code,
        account_name,
        amount,
        description,
        invoice_number,
        transaction_type,
        payroll_component,
        payee_normalized,
        record_hash,
        fy_load_complete
    from fallback
)

select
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
    d.fy_load_complete
from deduped as d
