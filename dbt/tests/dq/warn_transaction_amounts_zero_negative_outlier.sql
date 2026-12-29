-- Ported from dq/tests/assert_transaction_amounts_zero_negative_outlier.sql (DQ-owned) for RC-04; renamed to warn_*.
{{ config(severity='warn') }}
-- WARN: review list, not a blocker.
--  zero      : $0 payments/voids exist but often mean a parse error
--  negative  : legitimate for voids, refunds, reversals, credits; flag unless a record type says so
--  outlier   : |amount| >= var dq_amount_outlier_warn (default 10,000,000) - placeholder, tune per entity
select
    transaction_id,
    government_unit_id,
    amount,
    case
        when amount = 0 then 'zero'
        when amount < 0 then 'negative'
        else 'outlier'
    end as flag
from {{ ref('transaction') }}
where
    amount = 0
    or amount < 0
    or abs(amount) >= {{ var('dq_amount_outlier_warn', 10000000) }}
