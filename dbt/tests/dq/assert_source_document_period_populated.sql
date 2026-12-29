-- Ported from dq/tests/assert_source_document_period_populated.sql (DQ-owned) for RC-04.
{{ config(severity='warn') }}
-- WARN: documents without a period cannot be checked for "within fiscal period".
select
    source_document_id,
    government_unit_id,
    channel
from {{ ref('source_document') }}
where
    period_start is null
    or period_end is null
