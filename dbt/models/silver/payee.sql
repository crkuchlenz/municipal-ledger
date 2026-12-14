-- Canonical payees, one row per normalized name (cross-county).
-- payee_type from int_payee_classification, fail closed across aliases:
--   any alias individual -> individual; any alias unknown -> unknown; else government if any; else organization.
-- payee_hash: salted HMAC (DQ macro payee_public_id, salt from env ML_PAYEE_HASH_SALT or var).
--   SILVER ONLY, for internal dedupe. Never selected into gold.

with grouped as (
    select
        a.payee_id,
        min(a.payee_normalized)                                      as canonical_name,
        case
            when bool_or(c.payee_type = 'individual') then 'individual'
            when bool_or(c.payee_type = 'unknown') or count(c.payee_alias_id) = 0 then 'unknown'
            when bool_or(c.payee_type = 'government') then 'government'
            else 'organization'
        end                                                          as payee_type,
        count(a.payee_alias_id)                                      as alias_count
    from {{ ref('payee_alias') }} a
    left join {{ ref('int_payee_classification') }} c on c.payee_alias_id = a.payee_alias_id
    group by a.payee_id
)

select
    payee_id,
    canonical_name,
    payee_type,
    (payee_type = 'individual')                                 as is_individual,
    (payee_type in ('individual', 'unknown'))                   as is_suppressed,
    {{ ml_silver_payee_hash('canonical_name') }}                as payee_hash,
    cast(null as text)                                          as ein,
    alias_count
from grouped
