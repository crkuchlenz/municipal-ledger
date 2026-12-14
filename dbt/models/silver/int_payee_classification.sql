-- Payee classification, one row per silver.payee_alias. RESTRICTED (raw names).
-- Base rules are DQ's (dq/models/intermediate/int_payee_classification.sql), same decision order,
-- same seeds (seeds/dq/* symlinked from dq/seeds/) and same normalize macro. DQ owns rules and seeds.
--
-- DQ order (first match wins):
--   0 active override  1 sensitive context -> unknown (masked)  2 government list/keywords -> government
--   3 known vendor list -> organization  4 org suffix/keyword -> organization
--   5 individual-looking pattern -> individual  6 default -> unknown (masked)
--
-- Additions requested by the lead (round 2), applied only where DQ leaves the alias unknown,
-- so they can never unmask something DQ masks for privacy (override, sensitive context, individual):
--   A. source says the payee was redacted ("...(redacted)")           -> stays unknown
--   B. source vendor class map (seeds/proposed_for_dq/proposed_source_payee_class_map.csv)
--   C. org/government lexicon (seeds/proposed_for_dq/proposed_payee_lexicon.csv)
--   D. repeat vendor: same payee paid >= N times across >= M departments (vars), not person-like
-- Proposed seeds are NOT DQ-approved yet.
-- Output: payee_type, is_masked (fail closed: masked unless organization/government), classification_rule.

with alias as (
    select
        a.payee_alias_id,
        a.government_unit_id,
        a.source_system,
        a.payee_id,
        a.payee_raw                                   as raw_name,
        a.payee_normalized                            as name_norm,
        a.payee_source_class,
        a.occurrence_count,
        a.department_count
    from {{ ref('payee_alias') }} a
),

lines as (
    -- dedupe not needed for context; use all staged lines
    select
        {{ ml_surrogate_key(['u.government_unit_id', 'u.payee_raw']) }} as payee_alias_id,
        u.fund_name, u.department_name, u.account_name, u.description
    from {{ ref('int_payments_unioned') }} u
    where u.payee_raw is not null
),

ctx as (
    select distinct l.payee_alias_id
    from lines l
    join {{ ref('sensitive_context_keywords') }} k
      on upper(coalesce(l.fund_name, '') || ' ' || coalesce(l.department_name, '') || ' ' ||
               coalesce(l.account_name, '') || ' ' || coalesce(l.description, '')) like '%' || upper(k.keyword) || '%'
),

ovr as (
    select cast(payee_alias_id as text) as payee_alias_id, decision
    from {{ ref('payee_privacy_override') }}
    where cast(is_active as boolean)
),

dq as (
    select
        x.*,
        o.decision,
        c.payee_alias_id is not null as is_sensitive,
        case
            when o.decision = 'mask'                 then 'individual'
            when o.decision = 'unmask_government'    then 'government'
            when o.decision = 'unmask_organization'  then 'organization'
            when c.payee_alias_id is not null        then 'unknown'
            when g.name_norm is not null             then 'government'
            when x.name_norm ~ '{{ var("dq_government_keyword_regex", "(^| )(CITY OF|COUNTY OF|COUNTY|TOWNSHIP|STATE OF|SCHOOL DISTRICT|ISD|INDEPENDENT SCHOOL|PUBLIC SCHOOLS|TOWN OF|VILLAGE OF|HOUSING AUTHORITY|WATERSHED DISTRICT)( |$)") }}' then 'government'
            when v.name_norm is not null             then 'organization'
            when x.name_norm ~ '(^| )(LLC|L L C|INC|INCORPORATED|CORP|CORPORATION|COMPANY|CO|LTD|LP|LLP|PLLC|PLC|PC|PA|FOUNDATION|ASSOCIATION|ASSN|BANK|CREDIT UNION|UNIVERSITY|COLLEGE|CHURCH|MINISTRIES|HOSPITAL|CLINIC|SERVICES|SERVICE|GROUP|PARTNERS|HOLDINGS|ENTERPRISES|CONSTRUCTION|INSURANCE|SUPPLY)( |$)' then 'organization'
            when x.raw_name ~ '^[A-Z][A-Za-z''-]+,\s*[A-Z]'   then 'individual'
            when x.name_norm ~ '^[A-Z''-]+ [A-Z]( [A-Z''-]+)?$' then 'individual'
            else 'unknown'
        end as dq_payee_type,
        case
            when o.decision is not null              then 'override'
            when c.payee_alias_id is not null        then 'sensitive_context'
            when g.name_norm is not null             then 'government_list'
            when v.name_norm is not null             then 'vendor_list'
            else 'name_pattern'
        end as dq_rule
    from alias x
    left join ovr o using (payee_alias_id)
    left join ctx c using (payee_alias_id)
    left join {{ ref('government_entity_list') }} g on g.name_norm = x.name_norm
    left join {{ ref('known_vendor_list') }} v on v.name_norm = x.name_norm
),

lex as (
    select d.payee_alias_id, min(l.payee_type) as lex_type
    from dq d
    join {{ ref('proposed_payee_lexicon') }} l
      on (l.match_mode = 'word'      and d.name_norm ~ ('(^| )' || l.term || '( |$)'))
      or (l.match_mode = 'prefix'    and left(d.name_norm, length(l.term)) = l.term)
      or (l.match_mode = 'substring' and position(l.term in d.name_norm) > 0)
    group by d.payee_alias_id
),

src_map as (
    select d.payee_alias_id, min(m.payee_type) as src_type
    from dq d
    join {{ ref('proposed_source_payee_class_map') }} m
      on m.source_system = d.source_system
     and m.source_class = d.payee_source_class
    group by d.payee_alias_id
),

combined as (
    select
        d.*,
        case
            -- DQ decided (anything other than its default unknown), or privacy blocks: keep DQ
            when d.dq_payee_type <> 'unknown' or d.decision is not null or d.is_sensitive then d.dq_payee_type
            when d.raw_name ~* 'redacted' then 'unknown'
            when upper(d.raw_name) in ('PAYROLL', 'JOURNAL ENTRY') then 'unknown'
            when s.src_type is not null then s.src_type
            when l.lex_type is not null then l.lex_type
            when d.occurrence_count >= {{ var('repeat_vendor_min_rows', 3) }}
             and d.department_count >= {{ var('repeat_vendor_min_departments', 2) }}
             and d.raw_name !~ ','
             and d.name_norm !~ '^[A-Z''-]+ [A-Z]( [A-Z''-]+)?$'
                then 'organization'
            else 'unknown'
        end as payee_type,
        case
            when d.dq_payee_type <> 'unknown' or d.decision is not null or d.is_sensitive then d.dq_rule
            when d.raw_name ~* 'redacted' then 'source_redacted'
            when upper(d.raw_name) in ('PAYROLL', 'JOURNAL ENTRY') then 'placeholder_payee'
            when s.src_type is not null then 'proposed_source_class'
            when l.lex_type is not null then 'proposed_lexicon'
            when d.occurrence_count >= {{ var('repeat_vendor_min_rows', 3) }}
             and d.department_count >= {{ var('repeat_vendor_min_departments', 2) }}
             and d.raw_name !~ ','
             and d.name_norm !~ '^[A-Z''-]+ [A-Z]( [A-Z''-]+)?$'
                then 'proposed_repeat_vendor'
            else d.dq_rule
        end as classification_rule
    from dq d
    left join lex l using (payee_alias_id)
    left join src_map s using (payee_alias_id)
)

select
    payee_alias_id,
    government_unit_id,
    payee_id,
    raw_name,
    name_norm,
    dq_payee_type,
    payee_type,
    classification_rule,
    payee_type not in ('organization', 'government') as is_masked
from combined
