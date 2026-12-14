-- HARD FAIL (provenance): every published row exposes its source document and retrieval date,
-- and portal/CSV/PDF rows expose the source URL.
select g.transaction_id
from {{ ref('payment_public') }} g
left join {{ ref('source_document') }} d using (source_document_id)
where d.source_document_id is null
   or g.retrieved_at is null
   or (d.channel <> 'mgdpa_response' and (g.source_url is null or btrim(g.source_url) = ''))
