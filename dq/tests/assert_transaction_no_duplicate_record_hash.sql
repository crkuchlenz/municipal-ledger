-- WARN: same government unit + record_hash = likely the same payment loaded from two documents
-- (e.g. re-published portal export or overlapping PDF registers). Review before gold.
{{ config(severity='warn') }}
select government_unit_id, record_hash, count(*) as n
from {{ ref('transaction') }}
group by government_unit_id, record_hash
having count(*) > 1
