-- RC-04 replacement for legacy dq/tests/assert_gold_no_hash_columns.sql (gold.payment_public retired).
-- HARD FAIL (privacy, lead decision 0): gold must not contain ANY hash / dedupe / fingerprint column,
-- for masked or unmasked rows. The salted dedupe hash lives in silver only.
select
    table_schema,
    table_name,
    column_name
from information_schema.columns
where
    table_schema = '{{ ref("transaction_public").schema }}'
    and table_name = '{{ ref("transaction_public").identifier }}'
    and (
        column_name ilike '%hash%'
        or column_name ilike '%dedupe%'
        or column_name ilike '%fingerprint%'
        or column_name ilike '%hmac%'
        or column_name in ('payee_public_id', 'payee_hash', 'record_hash')
    )
