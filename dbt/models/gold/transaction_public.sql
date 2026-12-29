-- Public, API-facing transactions (gold). Every silver.transaction row is published:
-- payments, payroll and journal entries included (Charles, Dec 13 2026). Masking only hides
-- payee identity fields; it never drops rows.
-- Column contract for GET /v1/transactions: see CONTRACT_NOTES.md.
--
-- Masking:
--   * non-payroll: masked when payee_type is 'individual', 'unknown' or NULL, or payee is_suppressed.
--   * payroll (Charles, Dec 13 2026): gross-pay rows show employee name + amount (MN Stat. 13.43),
--     BUT only when the source actually names the employee. Deduction, benefit,
--     employer_contribution, net and unknown components are masked.
--     Round 3 (lead, Dec 13 2026): payroll rows whose source payee is literally 'Payroll' show
--     payee_name 'Payroll', payee_type 'aggregate', is_masked = false, because no person is named.
--     This covers all 666 Ramsey payroll rows. Payroll lines that DO name a person keep the rules above.
--   * sensitive context (hybrid grain, DQ-approved Dec 13 2026):
--       - description is ALWAYS NULL on is_sensitive_context rows (row level), even when the payee is shown;
--       - person-like / unknown aliases that appear on ANY sensitive row (alias_in_sensitive_context)
--         are masked on ALL their rows;
--       - organizational / government payees stay named everywhere.
--   * source-redacted payee labels ("...(redacted") are always masked.
--   masked rows: payee_name = 'Private individual'; NULL description, payee_address,
--                payee_id, payee_alias_id. check_number and invoice_number are KEPT.
--   always kept: transaction_date, amount, government unit, fund, department, account.

{{ config(
    materialized='gold_table',
    grants={'select': ['ml_grp_api_ro']}
) }}  {#- API indexes are built on __dbt_tmp by gold_table, before the swap; gold_table applies grants after the swap -#}

with t as (
    select * from {{ ref('transaction') }}
),

flagged as (
    select
        t.*,
        p.canonical_name,
        c.payee_type as classified_payee_type,
        (t.transaction_type <> 'payroll' and upper(btrim(coalesce(t.payee_raw, ''))) = 'EMPLOYEE')
            as is_employee_placeholder,
        -- named gross payroll: payroll, gross, and silver has an employee name (lead, Dec 14 2026)
        (
            t.transaction_type = 'payroll'
            and t.payroll_component = 'gross'
            and btrim(coalesce(t.payee_raw, '')) <> ''
            and upper(btrim(t.payee_raw)) not in ('PAYROLL', 'JOURNAL ENTRY')
            and t.payee_raw !~* 'redacted'
        ) as is_named_gross_payroll,
        case
            when t.transaction_type = 'payroll' and upper(trim(t.payee_raw)) = 'PAYROLL' then false
            when t.transaction_type = 'payroll'
                then
                    -- gross shows a name only when silver has an employee name; blank, placeholder
                    -- ('Journal Entry') or redacted payee fails closed (DQ, Dec 14 2026)
                    not (
                        t.payroll_component = 'gross'
                        and btrim(coalesce(t.payee_raw, '')) <> ''
                        and upper(btrim(t.payee_raw)) not in ('PAYROLL', 'JOURNAL ENTRY')
                        and t.payee_raw !~* 'redacted'
                    )
            -- aggregate placeholder (lead, Dec 14 2026)
            when upper(btrim(coalesce(t.payee_raw, ''))) = 'EMPLOYEE' then false
            else
                coalesce(t.is_source_redacted, false)
                or coalesce(c.is_masked, true)            -- fail closed: no classification row -> masked
                or coalesce(t.payee_type, 'unknown') not in ('organization', 'government')
                or coalesce(p.is_suppressed, false)
                or {{ sensitive_context_masks_payee('t.alias_in_sensitive_context', 'c.payee_type') }}
        end as is_masked
    from t
    left join {{ ref('payee') }} as p on t.payee_id = p.payee_id
    left join {{ ref('int_payee_classification') }} as c on t.payee_alias_id = c.payee_alias_id
)

select
    f.transaction_id,
    f.government_unit_id,
    g.name as government_unit_name,
    g.unit_type as government_unit_type,
    f.transaction_type,
    f.payroll_component,
    f.transaction_date,
    f.fiscal_year,
    f.fiscal_period,

    case
        when f.is_masked then '{{ var("masked_payee_label", "Private individual") }}'
        when f.transaction_type = 'payroll' and upper(trim(f.payee_raw)) = 'PAYROLL' then 'Payroll'
        when f.transaction_type <> 'payroll' and upper(btrim(coalesce(f.payee_raw, ''))) = 'EMPLOYEE' then 'Employee'
        else coalesce(f.canonical_name, f.payee_raw)
    end as payee_name,
    case
        when f.transaction_type = 'payroll' and upper(trim(f.payee_raw)) = 'PAYROLL' then 'aggregate'
        when f.transaction_type <> 'payroll' and upper(btrim(coalesce(f.payee_raw, ''))) = 'EMPLOYEE' then 'aggregate'
        when f.transaction_type = 'payroll' and f.is_masked then 'unknown'
        else coalesce(f.payee_type, 'unknown')
    end as payee_type,
    f.is_masked,
    -- Lead, Dec 14 2026: 'Employee' aggregate rows keep surrogate ids, like 'Payroll'.
    case when f.is_masked then null else f.payee_id end as payee_id,
    -- Named gross payroll rows: payee_alias_id NULL (lead alignment via DQ, Dec 14 2026); payee_id kept.
    case when f.is_masked or f.is_named_gross_payroll then null else f.payee_alias_id end as payee_alias_id,
    -- Employee rows and named gross payroll rows: address always NULL.
    -- DQ alignment: address always NULL on payroll gross rows (incl. literal 'Payroll'),
    -- literal 'Payroll' and 'Employee' rows.
    case
        when
            f.is_masked
            or f.payroll_component = 'gross'
            or upper(btrim(coalesce(f.payee_raw, ''))) = 'PAYROLL'
            or f.is_employee_placeholder
            then null
        else f.payee_address
    end as payee_address,

    cast(f.amount as numeric(14, 2)) as amount,
    f.currency,

    fu.source_code as fund_code,
    fu.name as fund_name,
    dp.source_code as department_code,
    dp.name as department_name,
    ac.source_code as account_code,
    ac.name as account_name,
    ac.ucoa_code,

    f.check_number,                                        -- kept on masked rows (Charles, Dec 13 2026)
    f.payment_method,
    -- description always NULL on Employee rows and named gross payroll rows (lead, Dec 14 2026)
    case
        when
            f.is_masked or f.is_sensitive_context or f.is_employee_placeholder or f.payroll_component = 'gross'
            then null
        else f.description
    end as description,
    f.is_sensitive_context,                                -- description always NULL when true (round 3)
    f.invoice_number,                                      -- kept on masked rows (Charles, Dec 13 2026)

    sd.channel as source_channel,
    f.source_document_id,
    sd.source_url,
    f.dq_flags
from flagged as f
left join {{ ref('government_unit') }} as g on f.government_unit_id = g.government_unit_id
left join {{ ref('fund') }} as fu on f.fund_id = fu.fund_id
left join {{ ref('department') }} as dp on f.department_id = dp.department_id
left join {{ ref('account') }} as ac on f.account_id = ac.account_id
left join {{ ref('source_document') }} as sd on f.source_document_id = sd.source_document_id
