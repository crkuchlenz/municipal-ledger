-- models/intermediate/int_payee_classification.sql  (SKETCH)
-- Grain: one row per silver.payee_alias (raw payee string per government unit).
-- Output: payee_type, is_masked, classification_rule, payee_internal_dedupe_hash (SILVER ONLY).
-- Silver model (contains raw names and the dedupe hash). Not readable by ml_api_ro; ml_transform and internal analysts may read it; never public.
--
-- Decision order (first match wins) - see payee_privacy_rule.md:
--   0 approved override (silver.payee_privacy_override, is_active)
--   1 sensitive-context rule -> mask regardless of name shape
--   2 government entity list / government keywords -> government (unmasked)
--   3 known vendor list -> organization (unmasked)
--   4 organization suffix / org keyword -> organization (unmasked)
--   5 individual-looking pattern -> individual (masked)
--   6 default -> unknown (MASKED)

with alias as (
    select
        a.payee_alias_id,
        a.government_unit_id,
        a.payee_id,
        a.raw_name,
        {{ normalize_payee_name('a.raw_name') }} as name_norm
    from {{ ref('payee_alias') }} a
),
ctx as (
    -- sensitive context: any transaction for this alias sits in a welfare/medical/benefit/
    -- refund/jury/restitution-type fund, department or account (list maintained as a seed)
    select distinct t.payee_alias_id
    from {{ ref('transaction') }} t
    left join {{ ref('fund') }} f using (fund_id)
    left join {{ ref('department') }} d using (department_id)
    left join {{ ref('account') }} ac using (account_id)
    join {{ ref('sensitive_context_keywords') }} k
      on upper(coalesce(f.name, '') || ' ' || coalesce(d.name, '') || ' ' ||
               coalesce(ac.name, '') || ' ' || coalesce(t.description, '')) like '%' || k.keyword || '%'
),
ovr as (
    select payee_alias_id, decision   -- decision: 'unmask_organization' | 'unmask_government' | 'mask'
    from {{ ref('payee_privacy_override') }}
    where is_active
)
select
    x.payee_alias_id,
    x.government_unit_id,
    x.payee_id,
    x.raw_name,
    x.name_norm,
    case
        when o.decision = 'mask'                 then 'individual'
        when o.decision = 'unmask_government'    then 'government'
        when o.decision = 'unmask_organization'  then 'organization'
        when c.payee_alias_id is not null        then 'unknown'
        when g.name_norm is not null             then 'government'
        when x.name_norm ~ '{{ var("dq_government_keyword_regex", "(^| )(CITY OF|COUNTY OF|COUNTY|TOWNSHIP|STATE OF|SCHOOL DISTRICT|ISD|INDEPENDENT SCHOOL|PUBLIC SCHOOLS|TOWN OF|VILLAGE OF|HOUSING AUTHORITY|WATERSHED DISTRICT)( |$)") }}' then 'government'
        when v.name_norm is not null             then 'organization'
        when x.name_norm ~ '(^| )(LLC|L L C|INC|INCORPORATED|CORP|CORPORATION|COMPANY|CO|LTD|LP|LLP|PLLC|PLC|PC|PA|FOUNDATION|ASSOCIATION|ASSN|BANK|CREDIT UNION|UNIVERSITY|COLLEGE|CHURCH|MINISTRIES|HOSPITAL|CLINIC|SERVICES|SERVICE|GROUP|PARTNERS|HOLDINGS|ENTERPRISES|CONSTRUCTION|INSURANCE|SUPPLY)( |$)' then 'organization'
        when x.raw_name ~ '^[A-Z][A-Za-z''-]+,\s*[A-Z]'   then 'individual'   -- "LAST, FIRST"
        when x.name_norm ~ '^[A-Z''-]+ [A-Z]( [A-Z''-]+)?$' then 'individual'  -- "FIRST M LAST" / "FIRST LAST" heuristic, weak
        else 'unknown'
    end as payee_type,
    case
        when o.decision is not null              then 'override'
        when c.payee_alias_id is not null        then 'sensitive_context'
        when g.name_norm is not null             then 'government_list'
        when v.name_norm is not null             then 'vendor_list'
        else 'name_pattern'
    end as classification_rule,
    -- MASK BY DEFAULT: only confident organization/government are shown
    case
        when o.decision = 'mask' then true
        when o.decision in ('unmask_organization', 'unmask_government') then false
        when c.payee_alias_id is not null then true
        else not (
            g.name_norm is not null
            or v.name_norm is not null
            or x.name_norm ~ '(^| )(LLC|L L C|INC|INCORPORATED|CORP|CORPORATION|COMPANY|CO|LTD|LP|LLP|PLLC|PLC|PC|PA|FOUNDATION|ASSOCIATION|ASSN|BANK|CREDIT UNION|UNIVERSITY|COLLEGE|CHURCH|MINISTRIES|HOSPITAL|CLINIC|SERVICES|SERVICE|GROUP|PARTNERS|HOLDINGS|ENTERPRISES|CONSTRUCTION|INSURANCE|SUPPLY)( |$)'
            or x.name_norm ~ '{{ var("dq_government_keyword_regex", "(^| )(CITY OF|COUNTY OF|COUNTY|TOWNSHIP|STATE OF|SCHOOL DISTRICT|ISD|INDEPENDENT SCHOOL|PUBLIC SCHOOLS|TOWN OF|VILLAGE OF|HOUSING AUTHORITY|WATERSHED DISTRICT)( |$)") }}'
        )
    end as is_masked,
    -- SILVER ONLY: internal dedupe. Never selected into gold (lead decision 0).
    {{ payee_internal_dedupe_hash('x.name_norm') }} as payee_internal_dedupe_hash
from alias x
left join ovr o using (payee_alias_id)
left join ctx c using (payee_alias_id)
left join {{ ref('government_entity_list') }} g on g.name_norm = x.name_norm
left join {{ ref('known_vendor_list') }} v on v.name_norm = x.name_norm
