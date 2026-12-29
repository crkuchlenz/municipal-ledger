{# Deterministic surrogate key: md5 of '|'-joined, null-safe parts. Portable to Iceberg/Trino later. #}
{% macro ml_surrogate_key(cols) -%}
md5(
{%- for c in cols %}
    coalesce(cast({{ c }} as text), '_null_'){{ " || '|' || " if not loop.last }}
{%- endfor %}
)
{%- endmacro %}

{# Normalize a payee/dimension name for matching: upper, trim, collapse whitespace, drop punctuation. #}
{% macro ml_normalize_name(col) -%}
nullif(trim(regexp_replace(regexp_replace(upper({{ col }}), '[^A-Z0-9 ]', '', 'g'), '\s+', ' ', 'g')), '')
{%- endmacro %}

{# Parse money text: handles "$1,234.50", "(12.00)" and "12.00-" negatives. Returns null if unparseable. #}
{% macro ml_parse_amount(col) -%}
{%- set cleaned = "trim(cast(" ~ col ~ " as text))" -%}
case
  when nullif({{ cleaned }}, '') is null then null
  when regexp_replace({{ cleaned }}, '[$,\s]', '', 'g') ~ '^\(.*\)$'
    then -1 * nullif(regexp_replace({{ cleaned }}, '[^0-9.]', '', 'g'), '')::numeric(14,2)
  when regexp_replace({{ cleaned }}, '[$,\s]', '', 'g') ~ '^-?[0-9]*\.?[0-9]+-$'
    then -1 * nullif(regexp_replace({{ cleaned }}, '[^0-9.]', '', 'g'), '')::numeric(14,2)
  when regexp_replace({{ cleaned }}, '[$,\s]', '', 'g') ~ '^-?[0-9]*\.?[0-9]+$'
    then regexp_replace({{ cleaned }}, '[^0-9.\-]', '', 'g')::numeric(14,2)
  else null
end
{%- endmacro %}

{# Safe date parse: ISO YYYY-MM-DD or US MM/DD/YYYY; anything else (or invalid) -> null, flagged downstream. #}
{% macro ml_parse_date(col) -%}
{%- set t = "trim(cast(" ~ col ~ " as text))" -%}
case
  when {{ t }} ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}' and pg_input_is_valid(left({{ t }}, 10), 'date')
    then left({{ t }}, 10)::date
  when {{ t }} ~ '^[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}$' and pg_input_is_valid({{ t }}, 'date')
    then to_date({{ t }}, 'MM/DD/YYYY')
  else null
end
{%- endmacro %}

{# Silver-only salted payee hash for internal dedupe (never exposed in gold).
   Same formula as DQ's payee_public_id, but the salt may come from env ML_PAYEE_HASH_SALT or
   dbt var ml_payee_hash_salt, and a missing salt yields NULL instead of failing the build.
   Requires pgcrypto (create extension pgcrypto). #}
{% macro ml_silver_payee_hash(normalized_col) -%}
{%- set salt = env_var('ML_PAYEE_HASH_SALT', '') or var('ml_payee_hash_salt', '') -%}
{%- if salt -%}
'p_' || left(encode(hmac({{ normalized_col }}, '{{ salt | replace("'", "''") }}', 'sha256'), 'hex'), 32)
{%- else -%}
cast(null as text)
{%- endif -%}
{%- endmacro %}

{#- bronze.ramsey_expenditures.is_complete_fy_load, or false when the column does not exist
    (the scratch ml-ae-pg16 bronze sample predates it). Same result as the staging expression. -#}
{% macro bronze_is_complete_fy_load(alias='') %}
  {%- set src_cols = adapter.get_columns_in_relation(source('bronze', 'ramsey_expenditures')) | map(attribute='name') | map('lower') | list %}
  {%- if 'is_complete_fy_load' in src_cols %}coalesce({{ alias }}is_complete_fy_load, false){%- else %}false{%- endif %}
{% endmacro %}
