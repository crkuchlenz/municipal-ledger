-- HARD FAIL (privacy): gold.payment_public must not carry raw/restricted columns.
-- payee_address MAY exist as a column (AE contract) but must be NULL on masked rows
-- (see assert_gold_masked_fields_null.sql).
select column_name
from information_schema.columns
where table_schema = '{{ ref("payment_public").schema }}'
  and table_name = '{{ ref("payment_public").identifier }}'
  and column_name in ('payee_raw', 'raw_name', 'canonical_name', 'payee_name_raw', 'employee_name',
                      'employee_id', 'address', 'street_address', 'ssn', 'tin',
                      'bank_account', 'account_number', 'routing_number', 'email', 'phone')
