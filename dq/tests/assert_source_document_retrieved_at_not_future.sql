-- HARD FAIL (provenance): retrieval date cannot be in the future.
select source_document_id, retrieved_at
from {{ ref('source_document') }}
where retrieved_at > now() + interval '1 day'
