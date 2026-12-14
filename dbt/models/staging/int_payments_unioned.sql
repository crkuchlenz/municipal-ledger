-- Union of all county staging models into one common contract.
-- Add each new county staging model to staging_models below.

{{ config(materialized='view') }}

{% set staging_models = ['stg_ramsey__payments'] %}  {# add 'stg_county2__payments' once county #2 is chosen and enabled #}

with unioned as (
{% for m in staging_models %}
    select * from {{ ref(m) }}
    {{ "union all" if not loop.last }}
{% endfor %}
)

select
    u.*,
    {{ ml_normalize_name('u.payee_raw') }} as payee_normalized,
    -- Raw record hash: content of the source row (not lineage), used for cross-load dedupe.
    {{ ml_surrogate_key([
        'u.government_unit_id', 'u.source_system', 'u.payment_date', 'u.check_number',
        'u.payee_raw', 'u.amount', 'u.fund_code', 'u.department_code', 'u.account_code',
        'u.description', 'u.invoice_number'
    ]) }} as record_hash
from unioned u
