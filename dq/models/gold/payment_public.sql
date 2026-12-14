-- models/gold/payment_public.sql  (SKETCH - masked published layer, revised after ML Data review)
-- Column names follow ML Analytics Engineering's dbt/models/gold/payment_public.sql.
-- AE owns the final model; this sketch shows the privacy + completeness contract only.
--
-- COMPLETENESS FIRST (Charles, relayed by ML Data, Dec 13 2026):
--   * every silver transaction from every account goes into gold, payroll and journal entries included
--   * NO row filter here: no WHERE on record type, payee, payroll component, or privacy.
--     Masking hides identity fields only and never drops rows.
--   * transaction_type: vendor_payment | payroll | journal_entry | other
--   * pay_component (payroll only): gross | deduction | benefit | garnishment | other | unknown; NULL otherwise
--   NOTE: AE's current dbt/models/silver/transaction.sql keeps only record_type = 'payment'.
--   That conflicts with completeness; flagged to AE/lead.
--
-- Privacy contract (ML Data decisions relayed Dec 13 2026):
--   * masked rows show payee_name = 'Private individual'
--   * masked rows carry NO payee identifier of any kind: payee_id, payee_alias_id and any
--     hash/dedupe column are NULL or absent (no linkage across rows)
--   * masked rows: description and payee_address = NULL; check_number and invoice_number are KEPT
--     (Charles decision relayed by ML Data, Dec 13 2026; overrides the earlier fail-closed null)
--   * payroll gross-pay rows SHOW the employee name (Minn. Stat. 13.43 subd. 2(a)(1); attorney review)
--     but carry no payee_id / payee_alias_id / hash, so they cannot be linked by id
--   * payroll deduction / benefit / garnishment / other / unknown lines: amount kept, identity masked
--   * unmasked org/government rows: normal surrogate payee_id, no hash
-- Raw names and the silver dedupe hash stay in silver (not readable by ml_api_ro).

{{ config(materialized='table') }}

with t as (
    select * from {{ ref('transaction') }}
),
flagged as (
    select
        t.*,
        pc.name_norm,
        pc.payee_type as classified_payee_type,
        (t.transaction_type = 'payroll' and t.pay_component = 'gross') as is_payroll_gross,
        case
            when t.transaction_type = 'payroll' and t.pay_component = 'gross' then false
            when t.transaction_type = 'payroll' then true      -- non-gross or unknown component: fail closed
            else coalesce(pc.is_masked, true)                  -- fail closed: no classification row -> masked
        end as is_masked
    from t
    left join {{ ref('int_payee_classification') }} pc using (payee_alias_id)
)
select
    f.transaction_id,
    f.government_unit_id,
    f.transaction_type,
    f.pay_component,
    f.transaction_date,
    f.amount,
    case when f.is_payroll_gross then coalesce(f.name_norm, f.payee_raw)
         when f.is_masked then '{{ var("masked_payee_label", "Private individual") }}'
         else coalesce(f.name_norm, 'Private individual') end      as payee_name,
    case when f.transaction_type = 'payroll' then 'individual'
         when f.is_masked and coalesce(f.classified_payee_type, 'unknown') in ('organization', 'government')
         then 'unknown' else coalesce(f.classified_payee_type, 'unknown') end as payee_type,
    f.is_masked,
    case when f.is_masked or f.is_payroll_gross then null else f.payee_id end       as payee_id,
    case when f.is_masked or f.is_payroll_gross then null else f.payee_alias_id end as payee_alias_id,
    case when f.is_masked or f.is_payroll_gross then null else f.payee_address end  as payee_address,
    f.check_number,                                               -- kept on masked rows (Charles, Dec 13)
    case when f.is_masked or f.is_payroll_gross then null else f.description end    as description,
    f.invoice_number,                                             -- kept on masked rows (Charles, Dec 13)
    f.fund_id,
    f.department_id,
    f.account_id,
    -- provenance
    f.source_document_id,
    f.source_row_ref,
    d.source_url,
    d.retrieved_at
from flagged f
join {{ ref('source_document') }} d using (source_document_id)
-- intentionally no WHERE clause: completeness first
