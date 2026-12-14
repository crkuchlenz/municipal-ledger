-- Every distinct raw payee string per government unit, with its normalized form.
-- payee_id resolution is a placeholder: exact match on normalized name.
-- Classification moved to int_payee_classification (DQ rules).
-- payee_normalized uses DQ's normalize_payee_name (macros/dq_payee_privacy.sql, symlinked from dq/).

with aliases as (
    select
        government_unit_id,
        payee_raw,
        max(source_system)          as source_system,
        max(payee_source_class)     as payee_source_class,
        count(*)                    as occurrence_count,
        count(distinct department_code) as department_count
    from {{ ref('int_payments_unioned') }}
    where payee_raw is not null
    group by government_unit_id, payee_raw
)

select
    {{ ml_surrogate_key(['government_unit_id', 'payee_raw']) }} as payee_alias_id,
    government_unit_id,
    source_system,
    payee_raw,
    {{ normalize_payee_name('payee_raw') }}                   as payee_normalized,
    {{ ml_surrogate_key([normalize_payee_name('payee_raw')]) }} as payee_id,
    payee_source_class,
    'exact_normalized'                                        as match_method,
    cast(1.00 as numeric(3,2))                                as match_confidence,
    occurrence_count,
    department_count
from aliases
