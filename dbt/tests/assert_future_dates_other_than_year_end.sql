-- FAIL: future-dated rows other than year-end period journal entries.
select
    transaction_id,
    transaction_date,
    transaction_type,
    fiscal_period
from {{ ref('transaction') }}
where
    transaction_date > current_date
    and not is_year_end_period_entry
