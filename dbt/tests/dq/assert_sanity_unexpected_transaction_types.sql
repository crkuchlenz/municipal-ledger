-- RC-04 sanity check: unexpected transaction types.
-- HARD FAIL: transaction_type outside the gold contract, NULL transaction_type, or a payroll_component
-- outside the accepted list (garnishment and other included, round 6).
select
    'silver.transaction' as relation,
    transaction_id,
    transaction_type,
    payroll_component
from {{ ref('transaction') }}
where
    transaction_type is null
    or transaction_type not in ('payment', 'payroll', 'journal_entry', 'transfer', 'refund', 'other')
    or (
        payroll_component is not null
        and payroll_component not in (
            'gross', 'deduction', 'benefit', 'garnishment', 'employer_contribution', 'net', 'other', 'unknown'
        )
    )

union all

select
    'gold.transaction_public' as relation,
    transaction_id,
    transaction_type,
    payroll_component
from {{ ref('transaction_public') }}
where
    transaction_type is null
    or transaction_type not in ('payment', 'payroll', 'journal_entry', 'transfer', 'refund', 'other')
    or (
        payroll_component is not null
        and payroll_component not in (
            'gross', 'deduction', 'benefit', 'garnishment', 'employer_contribution', 'net', 'other', 'unknown'
        )
    )
