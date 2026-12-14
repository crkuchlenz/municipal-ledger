-- All staged source lines, deduplicated: bronze is append-only, so keep the latest load
-- per (government_unit_id, source_document_id, source_row_ref).
-- Adds record_id (shared by transaction / journal_entry) and dimension keys.

{{ config(materialized='view') }}

with deduped as (
    select *
    from (
        select
            u.*,
            row_number() over (
                partition by u.government_unit_id, u.source_document_id, u.source_row_ref
                order by u.ingested_at desc, u.dlt_load_id desc
            ) as _rn
        from {{ ref('int_payments_unioned') }} u
    ) x
    where _rn = 1
)

select
    {{ ml_surrogate_key(['d.government_unit_id', 'd.source_document_id', 'd.source_row_ref']) }} as record_id,
    d.*,
    a.payee_alias_id,
    a.payee_id,
    f.fund_id,
    dp.department_id,
    ac.account_id
from deduped d
left join {{ ref('payee_alias') }} a
    on a.government_unit_id = d.government_unit_id
   and a.payee_raw = d.payee_raw
left join {{ ref('fund') }} f
    on f.government_unit_id = d.government_unit_id
   and f.source_code is not distinct from d.fund_code
   and f.name is not distinct from coalesce(d.fund_name, d.fund_code)
left join {{ ref('department') }} dp
    on dp.government_unit_id = d.government_unit_id
   and dp.source_code is not distinct from d.department_code
   and dp.name is not distinct from coalesce(d.department_name, d.department_code)
left join {{ ref('account') }} ac
    on ac.government_unit_id = d.government_unit_id
   and ac.source_code is not distinct from d.account_code
   and ac.name is not distinct from coalesce(d.account_name, d.account_code)
