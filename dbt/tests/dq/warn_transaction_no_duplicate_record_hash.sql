-- Ported from dq/tests/assert_transaction_no_duplicate_record_hash.sql (DQ-owned) for RC-04; renamed to warn_*.
-- WARN: same government unit + record_hash = likely the same payment loaded twice
-- (e.g. re-published portal export). Review before gold.
{{ config(severity='warn') }}
select
    government_unit_id,
    record_hash,
    count(*) as n
from {{ ref('transaction') }}
group by government_unit_id, record_hash
having count(*) > 1
