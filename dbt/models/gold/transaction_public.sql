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
--     Ramsey payroll rows have supplier 'Payroll' and no employee name, so gross rows show 'Payroll'
--     (a placeholder, not a person) - see README.
--   masked rows: payee_name = 'Private individual'; NULL description, payee_address,
--                payee_id, payee_alias_id. check_number and invoice_number are KEPT.
--   always kept: transaction_date, amount, government unit, fund, department, account.

{{ config(materialized='table') }}

with t as (
    select * from {{ ref('transaction') }}
),

flagged as (
    select
        t.*,
        p.canonical_name,
        case
            when t.transaction_type = 'payroll' then
                not (
                    t.payroll_component = 'gross'
                    and t.payee_raw is not null
                    and upper(trim(t.payee_raw)) <> 'PAYROLL'
                )
            else
                coalesce(t.payee_type, 'unknown') in ('individual', 'unknown')
                or coalesce(p.is_suppressed, false)
        end as is_masked
    from t
    left join {{ ref('payee') }} p on p.payee_id = t.payee_id
)

select
    f.transaction_id,
    f.government_unit_id,
    g.name                                                as government_unit_name,
    g.unit_type                                           as government_unit_type,
    f.transaction_type,
    f.payroll_component,
    f.transaction_date,
    f.fiscal_year,
    f.fiscal_period,

    case when f.is_masked then '{{ var("masked_payee_label", "Private individual") }}'
         else coalesce(f.canonical_name, f.payee_raw) end as payee_name,
    case when f.transaction_type = 'payroll' and f.is_masked then 'unknown'
         else coalesce(f.payee_type, 'unknown') end       as payee_type,
    f.is_masked,
    f.is_masked                                               as payee_is_masked,  -- DEPRECATED alias of is_masked; drop once ML API reads is_masked
    case when f.is_masked then null else f.payee_id end       as payee_id,
    case when f.is_masked then null else f.payee_alias_id end as payee_alias_id,
    case when f.is_masked then null else f.payee_address end  as payee_address,

    cast(f.amount as numeric(14,2))                       as amount,
    f.currency,

    fu.source_code                                        as fund_code,
    fu.name                                               as fund_name,
    dp.source_code                                        as department_code,
    dp.name                                               as department_name,
    ac.source_code                                        as account_code,
    ac.name                                               as account_name,
    ac.ucoa_code,

    f.check_number,                                        -- kept on masked rows (Charles, Dec 13 2026)
    f.payment_method,
    case when f.is_masked then null else f.description end as description,
    f.invoice_number,                                      -- kept on masked rows (Charles, Dec 13 2026)

    sd.channel                                            as source_channel,
    f.source_document_id,
    sd.source_url,
    f.dq_flags
from flagged f
left join {{ ref('government_unit') }} g on g.government_unit_id = f.government_unit_id
left join {{ ref('fund') }} fu on fu.fund_id = f.fund_id
left join {{ ref('department') }} dp on dp.department_id = f.department_id
left join {{ ref('account') }} ac on ac.account_id = f.account_id
left join {{ ref('source_document') }} sd on sd.source_document_id = f.source_document_id
