-- HARD FAIL (provenance): every source document needs a locator back to the source:
-- a source_url for portal/CSV/PDF downloads; storage_uri is always required (schema test)
-- and covers MGDPA responses that arrive as files/email attachments.
select source_document_id, channel, source_url, storage_uri
from {{ ref('source_document') }}
where storage_uri is null
   or (channel <> 'mgdpa_response' and (source_url is null or btrim(source_url) = ''))
