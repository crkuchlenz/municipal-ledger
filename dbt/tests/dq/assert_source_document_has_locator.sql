-- Ported from dq/tests/assert_source_document_has_locator.sql (DQ-owned) for RC-04.
-- HARD FAIL (provenance): every source document needs a locator back to the source.
-- Current silver.source_document has source_url but no storage_uri, so portal/CSV/PDF documents need a
-- non-blank source_url. MGDPA responses that arrive as files are reported too until a storage locator exists.
select
    source_document_id,
    channel,
    source_url
from {{ ref('source_document') }}
where
    source_url is null
    or btrim(source_url) = ''
