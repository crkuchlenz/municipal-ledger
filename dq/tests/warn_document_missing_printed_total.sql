{{ config(severity='warn') }}
-- WARN: documents with no printed/control total cannot be reconciled to the county's own figure.
select d.source_document_id, d.government_unit_id, d.channel
from {{ ref('source_document') }} d
left join {{ ref('source_document_control_total') }} c using (source_document_id)
where c.source_document_id is null
