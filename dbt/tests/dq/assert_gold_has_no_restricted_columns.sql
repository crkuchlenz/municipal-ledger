-- RC-04 replacement for legacy dq/tests/assert_gold_has_no_restricted_columns.sql (gold.payment_public retired).
-- HARD FAIL (privacy): gold.transaction_public must not carry raw/restricted columns.
-- payee_address may exist as a column (gold contract) but must be NULL on masked rows.
select column_name
from information_schema.columns
where
    table_schema = '{{ ref("transaction_public").schema }}'
    and table_name = '{{ ref("transaction_public").identifier }}'
    and column_name in (
        'payee_raw', 'raw_name', 'canonical_name', 'payee_name_raw', 'employee_name',
        'employee_id', 'address', 'street_address', 'ssn', 'tin',
        'bank_account', 'account_number', 'routing_number', 'email', 'phone'
    )
