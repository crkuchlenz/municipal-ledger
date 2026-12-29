-- Canonical transaction (silver). EVERY source line is kept: payments, payroll, journal entries.
-- Grain: one source line per (government_unit_id, source_document_id, source_row_ref).
-- payee_raw and payee_address are kept here (restricted silver); gold masks them.

select
    d.record_id as transaction_id,
    d.government_unit_id,
    d.source_system,
    d.source_document_id,
    d.source_row_ref,
    d.dlt_load_id,
    d.ingested_at,
    -- false = FY had no complete load; fallback latest-per-key (DQ warn)
    d.fy_load_complete,

    d.transaction_type,
    d.payroll_component,

    d.payment_date as transaction_date,
    d.fiscal_year,
    d.fiscal_period,
    d.check_number,
    d.payment_method,
    d.payment_status,

    d.payee_alias_id,
    d.payee_id,
    d.payee_raw,
    d.payee_address,
    case
        when d.transaction_type = 'payroll' and upper(trim(d.payee_raw)) = 'PAYROLL'
            then 'aggregate'                            -- placeholder payroll, no person named (round 3)
        when d.transaction_type <> 'payroll' and upper(trim(d.payee_raw)) = 'EMPLOYEE'
            -- reimbursement placeholder, no person named (lead, Dec 14 2026)
            then 'aggregate'
        else coalesce(c.payee_type, 'unknown')
    end as payee_type,
    c.classification_rule,
    -- row-level: this line's fund/department/account/description matches a DQ sensitive-context keyword.
    -- Gold nulls description on these rows (hybrid rule, DQ-approved).
    exists(
        select 1 from {{ ref('sensitive_context_keywords') }} as k
        where {{ sensitive_context_row_match(
            'd.fund_name', 'd.department_name', 'd.account_name', 'd.description', 'k.keyword'
        ) }}
    ) as is_sensitive_context,
    coalesce(c.alias_in_sensitive_context, false) as alias_in_sensitive_context,
    coalesce(c.is_source_redacted, false) as is_source_redacted,

    d.fund_id,
    d.department_id,
    d.account_id,

    d.amount,
    'USD' as currency,
    d.description,
    d.invoice_number,

    d.record_hash,
    (
        d.payment_date > current_date
        and d.transaction_type = 'journal_entry'
        and d.fiscal_period = 12
        and extract(month from d.payment_date) = 12
        and extract(day from d.payment_date) = 31
    ) as is_year_end_period_entry,
    array_remove(array[
        case when d.payment_date is null then 'missing_or_bad_date' end,
        case
            when
                d.payment_date > current_date
                and d.transaction_type = 'journal_entry' and d.fiscal_period = 12
                and extract(month from d.payment_date) = 12 and extract(day from d.payment_date) = 31
                then 'future_year_end_period_entry'
        end,
        case
            when
                d.payment_date > current_date
                and not (
                    d.transaction_type = 'journal_entry' and coalesce(d.fiscal_period, 0) = 12
                    and extract(month from d.payment_date) = 12 and extract(day from d.payment_date) = 31
                )
                then 'future_date'
        end,
        case when d.amount is null then 'missing_or_bad_amount' end,
        case when d.payee_raw is null then 'missing_payee' end,
        case when d.amount < 0 then 'negative_amount' end,
        case when d.account_id is null then 'missing_account' end,
        case when d.payment_status ilike 'void%' then 'voided' end
    ], null) as dq_flags
from {{ ref('int_source_lines_deduped') }} as d
left join {{ ref('int_payee_classification') }} as c
    on d.payee_alias_id = c.payee_alias_id
