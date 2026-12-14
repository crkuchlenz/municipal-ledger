{{ config(severity='warn') }}
-- WARN: documents without a period cannot be checked for "within fiscal period".
select source_document_id, government_unit_id, channel
from {{ ref('source_document') }}
where period_start is null or period_end is null
