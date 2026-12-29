-- VENDORED COPY of dq/macros/payee_privacy.sql (owner: ML DQ). Re-sync from dq/; do not edit here.
-- macros/payee_privacy.sql  (SKETCH, revised Dec 13 2026 after ML Data review)
-- Helpers for payee_privacy_rule.md. Postgres dialect.
--
-- Lead decision 0/3: gold and the API expose NO identifier of any kind for masked payees
-- (no salted hash, no surrogate id). The salted hash lives in SILVER ONLY, for internal dedupe.
-- Unmasked (organization/government) payees use the normal surrogate payee_id and no hash.

{% macro normalize_payee_name(col) -%}
{# upper-case, trim, collapse whitespace, drop periods/commas, unify & -> AND #}
regexp_replace(
  regexp_replace(
    replace(replace(replace(upper(btrim({{ col }})), '.', ''), ',', ''), '&', ' AND '),
  '\s+', ' ', 'g'),
'^THE ', '')
{%- endmacro %}

{% macro payee_internal_dedupe_hash(normalized_col) -%}
{# SILVER ONLY. Salted HMAC-SHA256 of the normalized payee name, first 32 hex chars.
   Purpose: internal dedupe / grouping of the same payee across loads and counties without
   copying raw names around. NEVER select this column into gold or any API response.
   Salt: env var ML_PAYEE_HASH_SALT (never committed). Requires pgcrypto (Platform/DevOps).
   Build fails if the salt is unset. Names are low-entropy, so anyone holding the salt could
   brute-force it; keep the salt secret. #}
{%- set salt = env_var('ML_PAYEE_HASH_SALT', '') -%}
{%- if not salt and execute -%}
  {{ exceptions.raise_compiler_error("ML_PAYEE_HASH_SALT is not set; refusing to build silver dedupe hashes.") }}
{%- endif -%}
'd_' || left(encode(hmac({{ normalized_col }}, '{{ salt }}', 'sha256'), 'hex'), 32)
{%- endmacro %}

{# Hybrid sensitive-context grain (DQ, Dec 13 2026): a row is sensitive when fund, department,
   account or description contains a sensitive_context_keywords term. Gold nulls description
   on every matching row. #}
{% macro sensitive_context_row_match(fund_name, department_name, account_name, description, keyword) -%}
upper(
  coalesce({{ fund_name }}, '')
  || ' '
  || coalesce({{ department_name }}, '')
  || ' '
  || coalesce({{ account_name }}, '')
  || ' '
  || coalesce({{ description }}, '')
) like '%' || {{ keyword }} || '%'
{%- endmacro %}

{# Alias-level sensitive-context masking: person-like / unknown / NULL payee types that appear
   on any sensitive row are masked on all of that alias's rows. Organization and government
   payees stay named. #}
{% macro sensitive_context_masks_payee(alias_in_sensitive_context, payee_type) -%}
(
  coalesce({{ alias_in_sensitive_context }}, false)
  and coalesce({{ payee_type }}, 'unknown') not in ('organization', 'government')
)
{%- endmacro %}
