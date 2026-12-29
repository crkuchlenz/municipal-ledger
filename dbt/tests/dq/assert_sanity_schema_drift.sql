-- RC-04 sanity check: schema drift.
-- HARD FAIL: bronze.ramsey_expenditures or gold.transaction_public no longer has the expected columns,
-- or has columns that are not in the expected list. Update the lists only with a reviewed contract change.
{%- set bronze_expected = [
    'payment_date', 'fiscal_year', 'fiscal_period', 'business_unit', 'transaction_number', 'transaction_line',
    'budget_reference', 'category', 'fund_code', 'fund_type', 'fund_name', 'service_team', 'department_code',
    'department_name', 'division_name', 'unit_name', 'program_code', 'program_name', 'project_id',
    'project_grant_name', 'account_code', 'account_name', 'supplier_id', 'supplier_name', 'invoice_id',
    'description', 'amount', 'entry_type', 'payment_id', 'payment_method', 'payment_number', 'payment_status',
    'procurement_eligible', 'cert_supplier', 'cert_classification', 'cert_description', 'woman_owned',
    'minority_owned', 'ethnicity', 'primary_key', 'supplier_classification',
    'source_document_id', 'ingested_at', 'is_complete_fy_load', '_dlt_load_id', '_dlt_id'
] %}
{%- set gold_expected = [
    'transaction_id', 'government_unit_id', 'government_unit_name', 'government_unit_type', 'transaction_type',
    'payroll_component', 'transaction_date', 'fiscal_year', 'fiscal_period', 'payee_name', 'payee_type',
    'is_masked', 'payee_id', 'payee_alias_id', 'payee_address', 'amount', 'currency',
    'fund_code', 'fund_name', 'department_code', 'department_name', 'account_code', 'account_name', 'ucoa_code',
    'check_number', 'payment_method', 'description', 'is_sensitive_context', 'invoice_number', 'source_channel',
    'source_document_id', 'source_url', 'dq_flags'
] %}
{%- set bronze_actual = adapter.get_columns_in_relation(source('bronze', 'ramsey_expenditures'))
    | map(attribute='name') | map('lower') | list %}
{%- set gold_actual = adapter.get_columns_in_relation(ref('transaction_public'))
    | map(attribute='name') | map('lower') | list %}
{%- set problems = [] %}
{%- if execute %}
    {%- for c in bronze_expected if c not in bronze_actual %}
        {%- do problems.append(('bronze.ramsey_expenditures', c, 'missing_column')) %}
    {%- endfor %}
    {%- for c in bronze_actual if c not in bronze_expected %}
        {%- do problems.append(('bronze.ramsey_expenditures', c, 'unexpected_column')) %}
    {%- endfor %}
    {%- for c in gold_expected if c not in gold_actual %}
        {%- do problems.append(('gold.transaction_public', c, 'missing_column')) %}
    {%- endfor %}
    {%- for c in gold_actual if c not in gold_expected %}
        {%- do problems.append(('gold.transaction_public', c, 'unexpected_column')) %}
    {%- endfor %}
{%- endif %}

{%- if problems | length == 0 %}
    select
        cast(null as text) as relation,
        cast(null as text) as column_name,
        cast(null as text) as problem
    where false
{%- else %}
    select
        v.relation,
        v.column_name,
        v.problem
    from (
        values
        {%- for p in problems %}
                ('{{ p[0] }}', '{{ p[1] }}', '{{ p[2] }}'){{ "," if not loop.last }}
        {%- endfor %}
    ) as v (relation, column_name, problem)
{%- endif %}
