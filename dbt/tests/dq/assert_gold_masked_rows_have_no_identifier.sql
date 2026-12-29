-- VENDORED from dq/tests/assert_gold_masked_rows_have_no_identifier.sql (DQ-owned, re-sync from dq/). Adapted names:
-- payment_public -> transaction_public, pay_component -> payroll_component.
-- HARD FAIL (privacy, lead decision 0): masked gold rows carry NO identifier of any kind.
-- Lead alignment Dec 14 2026: named payroll gross rows KEEP payee_id (13.43 subd. 2(a) employee id, never SSN)
-- but not payee_alias_id. Aggregate placeholders 'Payroll' / 'Employee' keep their surrogate ids.
-- Checks the known id columns; assert_gold_no_hash_columns.sql covers hash columns existing at all.
select
    transaction_id,
    payee_id,
    payee_alias_id
from {{ ref('transaction_public') }}
where
    (is_masked and (payee_id is not null or payee_alias_id is not null))
    or (
        transaction_type = 'payroll' and payroll_component = 'gross' and payee_name <> 'Payroll'
        and payee_alias_id is not null
    )
