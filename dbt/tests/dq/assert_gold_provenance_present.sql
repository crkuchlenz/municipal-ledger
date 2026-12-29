-- RC-04 replacement for legacy dq/tests/assert_gold_provenance_present.sql (gold.payment_public retired).
-- HARD FAIL (provenance): every published row links to a known source document, and portal/CSV/PDF rows
-- expose the source URL. Gold has no retrieved_at column; load timestamps stay in silver
-- (silver.transaction.ingested_at, silver.source_document.last_ingested_at).
select g.transaction_id
from {{ ref('transaction_public') }} as g
left join {{ ref('source_document') }} as d on g.source_document_id = d.source_document_id
where
    g.source_document_id is null
    or d.source_document_id is null
    or (d.channel <> 'mgdpa_response' and (g.source_url is null or btrim(g.source_url) = ''))
