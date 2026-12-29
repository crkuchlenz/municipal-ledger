-- VENDORED LOGIC from dq/models/intermediate/int_payee_classification.sql (DQ-owned, re-sync from dq/).
-- Adapted only for column names: DQ reads payee_alias.raw_name; ours is payee_raw (aliased to raw_name below).
-- Our payee_normalized is already DQ's normalize_payee_name, reused as name_norm.
-- Not copied: DQ's payee_internal_dedupe_hash output (silver.payee.payee_hash covers internal dedupe).
-- Payee classification, one row per silver.payee_alias. RESTRICTED (raw names).
--
-- Decision order (first match wins) - see dq/payee_privacy_rule.md:
--   0  approved override (payee_privacy_override, is_active)
--   0b source says the payee was redacted ("...(redacted")            -> unknown (masked)
--   0c placeholder payees 'JOURNAL ENTRY'                               -> unknown (masked)
--      placeholder 'PAYROLL' -> unknown here; gold shows the literal 'Payroll' unmasked, payee_type 'aggregate'
--   1  government entity list / government keywords -> government (unmasked)
--   2  known vendor list -> organization (unmasked)
--   3  organization suffix / org keyword -> organization (unmasked)
--   4  individual-looking pattern -> individual (masked)
--   5  source supplier class map (source_payee_class_map), only if not person-like
--   6  org/government lexicon (payee_lexicon), only if not person-like
--   7  default -> unknown (MASKED)
--
-- Sensitive context (hybrid grain, DQ-approved Dec 13 2026):
--   * description: sensitive flag per ROW (silver.transaction.is_sensitive_context); gold nulls it.
--   * payee masking for person-like / unknown payees: per ALIAS (alias_in_sensitive_context); gold masks
--     such aliases on ALL their rows.
--   * organizational / government payees stay named everywhere.
-- Repeat-vendor rule: NOT adopted by DQ.

with alias as (
    select
        a.payee_alias_id,
        a.government_unit_id,
        a.payee_id,
        a.payee_raw as raw_name,   -- column mapping: ours payee_raw
        a.payee_normalized as name_norm,
        a.source_system,
        a.payee_source_class
    from {{ ref('payee_alias') }} as a
),

lines as (
    select
        {{ ml_surrogate_key(['u.government_unit_id', 'u.payee_raw']) }} as payee_alias_id,
        u.fund_name,
        u.department_name,
        u.account_name,
        u.description
    from {{ ref('int_fy_load_selected') }} as u
    where u.payee_raw is not null
),

ctx as (
    -- alias-level: alias appears on at least one sensitive-context row
    select distinct l.payee_alias_id
    from lines as l
    inner join {{ ref('sensitive_context_keywords') }} as k
        on {{ sensitive_context_row_match(
            'l.fund_name', 'l.department_name', 'l.account_name', 'l.description', 'k.keyword'
        ) }}
),

ovr as (
    -- 'unmask_organization' | 'unmask_government' | 'mask'
    select
        cast(payee_alias_id as text) as payee_alias_id,
        decision
    from {{ ref('payee_privacy_override') }}
    where cast(is_active as boolean)
),

base as (
    select
        x.*,
        o.decision,
        (x.raw_name ~* 'redacted') as is_source_redacted,
        (upper(btrim(x.raw_name)) in ('PAYROLL', 'JOURNAL ENTRY', 'EMPLOYEE')) as is_placeholder,
        -- person-like: "LAST, FIRST" (unless an org suffix follows the comma, e.g. "GBR, INC"),
        -- or "FIRST M LAST" / "FIRST LAST"
        (
            (
                x.raw_name ~ '^[A-Z][A-Za-z''-]+,\s*[A-Z]'
                and x.name_norm !~ '(^| )(INC|LLC|CORP|CO|LTD|PC|PA|PLLC|LP|LLP)( |$)'
            )
            or x.name_norm ~ '^[A-Z''-]+ [A-Z]( [A-Z''-]+)?$'
        ) as is_person_like,
        (g.name_norm is not null) as in_gov_list,
        (v.name_norm is not null) as in_vendor_list,
        (
            x.name_norm
            ~ '{{ var(
                "dq_government_keyword_regex",
                "(^| )(CITY OF|COUNTY OF|COUNTY|TOWNSHIP|STATE OF|SCHOOL DISTRICT|ISD"
                "|INDEPENDENT SCHOOL|PUBLIC SCHOOLS|TOWN OF|VILLAGE OF|HOUSING AUTHORITY|WATERSHED DISTRICT)( |$)"
            ) }}'
        ) as gov_keyword,
        (
            x.name_norm
            ~ (
                '(^| )(LLC|L L C|INC|INCORPORATED|CORP|CORPORATION|COMPANY|CO|LTD|LP|LLP|PLLC|PLC|PC|PA'
                '|FOUNDATION|ASSOCIATION|ASSN|BANK|CREDIT UNION|UNIVERSITY|COLLEGE|CHURCH|MINISTRIES|HOSPITAL'
                '|CLINIC|SERVICES|SERVICE|GROUP|PARTNERS|HOLDINGS|ENTERPRISES|CONSTRUCTION|INSURANCE|SUPPLY)( |$)'
            )
        ) as org_keyword
    from alias as x
    left join ovr as o on x.payee_alias_id = o.payee_alias_id
    left join {{ ref('government_entity_list') }} as g on x.name_norm = g.name_norm
    left join {{ ref('known_vendor_list') }} as v on x.name_norm = v.name_norm
),

src_map as (
    select
        b.payee_alias_id,
        min(m.payee_type) as src_type
    from base as b
    inner join {{ ref('source_payee_class_map') }} as m
        on
            b.source_system = m.source_system
            and b.payee_source_class = m.source_class
    where m.payee_type in ('organization', 'government')
    group by b.payee_alias_id
),

lex as (
    select
        b.payee_alias_id,
        min(l.payee_type) as lex_type
    from base as b
    inner join {{ ref('payee_lexicon') }} as l
        on
            (l.match_mode = 'word' and b.name_norm ~ ('(^| )' || l.term || '( |$)'))
            or (l.match_mode = 'prefix' and left(b.name_norm, length(l.term)) = l.term)
            or (l.match_mode = 'substring' and position(l.term in b.name_norm) > 0)
    group by b.payee_alias_id
),

decided as (
    select
        b.*,
        case
            when b.decision = 'mask' then 'individual'
            when b.decision = 'unmask_government' then 'government'
            when b.decision = 'unmask_organization' then 'organization'
            when b.is_source_redacted then 'unknown'
            when b.is_placeholder then 'unknown'
            when b.in_gov_list or b.gov_keyword then 'government'
            when b.in_vendor_list or b.org_keyword then 'organization'
            when b.is_person_like then 'individual'
            when s.src_type is not null then s.src_type
            when l.lex_type is not null then l.lex_type
            else 'unknown'
        end as payee_type,
        case
            when b.decision is not null then 'override'
            when b.is_source_redacted then 'source_redacted'
            when b.is_placeholder then 'placeholder_payee'
            when b.in_gov_list then 'government_list'
            when b.gov_keyword then 'government_keyword'
            when b.in_vendor_list then 'vendor_list'
            when b.org_keyword then 'org_keyword'
            when b.is_person_like then 'person_like_pattern'
            when s.src_type is not null then 'source_class_map'
            when l.lex_type is not null then 'lexicon'
            else 'default_unknown'
        end as classification_rule
    from base as b
    left join src_map as s on b.payee_alias_id = s.payee_alias_id
    left join lex as l on b.payee_alias_id = l.payee_alias_id
)

select
    d.payee_alias_id,
    d.government_unit_id,
    d.payee_id,
    d.raw_name,
    d.name_norm,
    d.payee_type,
    d.classification_rule,
    d.is_person_like,
    d.is_source_redacted,
    exists(
        select 1 from ctx as c
        where c.payee_alias_id = d.payee_alias_id
    ) as alias_in_sensitive_context,
    -- MASK BY DEFAULT: only confident organization/government are shown
    d.payee_type not in ('organization', 'government') as is_masked
from decided as d
