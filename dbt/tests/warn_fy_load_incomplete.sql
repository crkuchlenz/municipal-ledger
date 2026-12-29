-- DQ-facing WARN: fiscal years whose silver rows came from the fallback (no complete FY load yet,
-- latest row per primary_key). Rows the source deleted may still be present for these FYs.
{{ config(severity='warn') }}
select
    government_unit_id,
    source_document_id,
    fiscal_year,
    count(*) as row_count
from {{ ref('transaction') }}
where not fy_load_complete
group by 1, 2, 3
