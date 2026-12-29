-- Ported from dq/tests/assert_transaction_dates_future_or_before_floor.sql (DQ-owned) for RC-04.
-- The future-date half is covered by AE's assert_future_dates_other_than_year_end (fails) and
-- warn_future_year_end_period_entries (warns), so this test keeps only the floor check.
-- HARD FAIL: transaction_date before a sane floor (var dq_date_floor, default 1990-01-01).
select
    transaction_id,
    government_unit_id,
    transaction_date
from {{ ref('transaction') }}
where transaction_date < date '{{ var("dq_date_floor", "1990-01-01") }}'
