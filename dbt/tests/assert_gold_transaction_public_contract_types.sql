-- RC-03: exact physical types of gold.transaction_public (gold contract v1).
-- dbt's enforced contract compares type families only: it accepts numeric(12, 2) where the contract says
-- numeric(14, 2), and builds the column as numeric(12, 2). This error test checks every column's exact
-- type (precision and scale included), its position, and that there are exactly 33 columns.
with expected (ordinal_position, column_name, exact_type) as (
    values
        (1, 'transaction_id', 'text'),
        (2, 'government_unit_id', 'text'),
        (3, 'government_unit_name', 'text'),
        (4, 'government_unit_type', 'text'),
        (5, 'transaction_type', 'text'),
        (6, 'payroll_component', 'text'),
        (7, 'transaction_date', 'date'),
        (8, 'fiscal_year', 'integer'),
        (9, 'fiscal_period', 'integer'),
        (10, 'payee_name', 'text'),
        (11, 'payee_type', 'text'),
        (12, 'is_masked', 'boolean'),
        (13, 'payee_id', 'text'),
        (14, 'payee_alias_id', 'text'),
        (15, 'payee_address', 'text'),
        (16, 'amount', 'numeric(14,2)'),
        (17, 'currency', 'text'),
        (18, 'fund_code', 'text'),
        (19, 'fund_name', 'text'),
        (20, 'department_code', 'text'),
        (21, 'department_name', 'text'),
        (22, 'account_code', 'text'),
        (23, 'account_name', 'text'),
        (24, 'ucoa_code', 'text'),
        (25, 'check_number', 'text'),
        (26, 'payment_method', 'text'),
        (27, 'description', 'text'),
        (28, 'is_sensitive_context', 'boolean'),
        (29, 'invoice_number', 'text'),
        (30, 'source_channel', 'text'),
        (31, 'source_document_id', 'text'),
        (32, 'source_url', 'text'),
        (33, 'dq_flags', 'text[]')
),

actual as (
    select
        a.attnum as ordinal_position,
        cast(a.attname as text) as column_name,
        format_type(a.atttypid, a.atttypmod) as exact_type
    from pg_attribute as a
    where
        a.attrelid = cast('{{ ref('transaction_public') }}' as regclass)
        and a.attnum > 0
        and not a.attisdropped
)

select
    e.column_name as expected_column,
    e.exact_type as expected_type,
    a.column_name as actual_column,
    a.exact_type as actual_type,
    coalesce(e.ordinal_position, a.ordinal_position) as ordinal_position
from expected as e
full outer join actual as a
    on e.ordinal_position = a.ordinal_position
where
    e.column_name is distinct from a.column_name
    or e.exact_type is distinct from a.exact_type
