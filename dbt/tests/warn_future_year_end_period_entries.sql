-- WARN: future-dated year-end period journal entries (Ramsey: 47 lines dated 2026-12-31,
-- fiscal period 12, payment_method 'Journal Entry'). Other future dates fail in
-- assert_future_dates_other_than_year_end.
{{ config(severity='warn') }}

select
    transaction_id,
    transaction_date,
    transaction_type,
    fiscal_period
from {{ ref('transaction') }}
where
    transaction_date > current_date
    and is_year_end_period_entry
