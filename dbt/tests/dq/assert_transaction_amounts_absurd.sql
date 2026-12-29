-- Ported from dq/tests/assert_transaction_amounts_absurd.sql (DQ-owned) for RC-04.
-- HARD FAIL: amounts beyond numeric sense for a single local-government payment.
-- Threshold is a placeholder (var dq_amount_absurd_fail, default 1,000,000,000).
select
    transaction_id,
    government_unit_id,
    amount
from {{ ref('transaction') }}
where abs(amount) >= {{ var('dq_amount_absurd_fail', 1000000000) }}
