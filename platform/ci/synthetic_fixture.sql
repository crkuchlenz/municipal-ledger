-- platform/ci/synthetic_fixture.sql
-- Synthetic data for CI and local platform checks. No real transactions, no real people.
-- Run as the admin user on a freshly initialized platform database, AFTER
-- platform/db/init/01-schemas.sql and 02-roles-and-grants.sh.
--
-- Lands a Ramsey-shaped bronze.ramsey_expenditures table that dbt can build, plus
-- reference.counties and a gold.internal_audit table that ml_api_ro must not read.
-- silver/gold models are created by dbt, not by this fixture.

SET ROLE ml_ingest;

CREATE TABLE bronze.ramsey_expenditures (
    payment_date TEXT,
    fiscal_year TEXT,
    fiscal_period TEXT,
    business_unit TEXT,
    transaction_number TEXT,
    transaction_line TEXT,
    budget_reference TEXT,
    category TEXT,
    fund_code TEXT,
    fund_type TEXT,
    fund_name TEXT,
    service_team TEXT,
    department_code TEXT,
    department_name TEXT,
    division_name TEXT,
    unit_name TEXT,
    program_code TEXT,
    program_name TEXT,
    project_id TEXT,
    project_grant_name TEXT,
    account_code TEXT,
    account_name TEXT,
    supplier_id TEXT,
    supplier_name TEXT,
    invoice_id TEXT,
    description TEXT,
    amount TEXT,
    entry_type TEXT,
    payment_id TEXT,
    payment_method TEXT,
    payment_number TEXT,
    payment_status TEXT,
    procurement_eligible TEXT,
    cert_supplier TEXT,
    cert_classification TEXT,
    cert_description TEXT,
    woman_owned TEXT,
    minority_owned TEXT,
    ethnicity TEXT,
    primary_key TEXT,
    supplier_classification TEXT,
    source_document_id TEXT,
    ingested_at TIMESTAMP,
    is_complete_fy_load BOOLEAN,
    _dlt_load_id TEXT,
    _dlt_id TEXT
);

INSERT INTO
    bronze.ramsey_expenditures (
        payment_date, fiscal_year, fiscal_period, fund_code, fund_name,
        department_code, department_name, account_code, account_name,
        supplier_name, invoice_id, description, amount, payment_method,
        payment_number, payment_status, primary_key, source_document_id,
        ingested_at, is_complete_fy_load, _dlt_load_id, _dlt_id
    )
VALUES
    -- Organization vendor payment (unmasked).
    (
        '2025-06-15T00:00:00.000', '2025', '6', '100', 'GENERAL FUND',
        '10', 'SYNTHETIC DEPARTMENT', '5000', 'OFFICE SUPPLIES',
        'SYNTHETIC VENDOR LLC', 'INV-2501', 'Paper and toner', '110.00', 'Check',
        'CHK2501', 'Paid', 'SYN-2501', '4htu-nawa',
        NOW() - INTERVAL '2 days', TRUE, 'L2', 'dlt-SYN-2501'
    ),
    -- Person-like payee (masked).
    (
        '2025-06-15T00:00:00.000', '2025', '6', '100', 'GENERAL FUND',
        '10', 'SYNTHETIC DEPARTMENT', '5000', 'OFFICE SUPPLIES',
        'SYNTHETIC PERSON ALPHA', 'INV-2502', 'Refund', '55.00', 'Check',
        'CHK2502', 'Paid', 'SYN-2502', '4htu-nawa',
        NOW() - INTERVAL '2 days', TRUE, 'L2', 'dlt-SYN-2502'
    ),
    -- Literal Payroll gross (aggregate, unmasked placeholder).
    (
        '2025-06-15T00:00:00.000', '2025', '6', '100', 'GENERAL FUND',
        '10', 'SYNTHETIC DEPARTMENT', '6100', 'SALARIES PERMANENT',
        'Payroll', NULL, 'Payroll gross', '1000.00', 'Payroll',
        'CHK2503', 'Paid', 'SYN-2503', '4htu-nawa',
        NOW() - INTERVAL '2 days', TRUE, 'L2', 'dlt-SYN-2503'
    ),
    -- Payroll deduction (masked).
    (
        '2025-06-15T00:00:00.000', '2025', '6', '100', 'GENERAL FUND',
        '10', 'SYNTHETIC DEPARTMENT', '6200', 'DEFERRED COMPENSATION',
        'Payroll', NULL, 'Payroll deduction', '-200.00', 'Payroll',
        'CHK2504', 'Paid', 'SYN-2504', '4htu-nawa',
        NOW() - INTERVAL '2 days', TRUE, 'L2', 'dlt-SYN-2504'
    ),
    -- Employee reimbursement placeholder.
    (
        '2025-06-15T00:00:00.000', '2025', '6', '100', 'GENERAL FUND',
        '10', 'SYNTHETIC DEPARTMENT', '5000', 'OFFICE SUPPLIES',
        'Employee', 'INV-2505', 'Mileage memo', '25.00', 'Check',
        'CHK2505', 'Paid', 'SYN-2505', '4htu-nawa',
        NOW() - INTERVAL '2 days', TRUE, 'L2', 'dlt-SYN-2505'
    ),
    -- Journal entry placeholder.
    (
        '2025-06-15T00:00:00.000', '2025', '6', '100', 'GENERAL FUND',
        '10', 'SYNTHETIC DEPARTMENT', '5000', 'OFFICE SUPPLIES',
        'JOURNAL ENTRY', NULL, 'Year-end adjustment', '-10.00', 'Journal Entry',
        NULL, 'Paid', 'SYN-2506', '4htu-nawa',
        NOW() - INTERVAL '2 days', TRUE, 'L2', 'dlt-SYN-2506'
    ),
    -- Government payee in a sensitive context: name stays, description is nulled in gold.
    (
        '2025-06-15T00:00:00.000', '2025', '6', '100', 'GENERAL FUND',
        '10', 'SYNTHETIC DEPARTMENT', '7000', 'GENERAL ASSISTANCE',
        'CITY OF SYNTHETIC', 'INV-2507', 'Client assistance payment', '300.00', 'Check',
        'CHK2507', 'Paid', 'SYN-2507', '4htu-nawa',
        NOW() - INTERVAL '2 days', TRUE, 'L2', 'dlt-SYN-2507'
    ),
    -- Person-like payee in a sensitive context (masked on all rows of the alias).
    (
        '2025-06-16T00:00:00.000', '2025', '6', '100', 'GENERAL FUND',
        '10', 'SYNTHETIC DEPARTMENT', '7000', 'GENERAL ASSISTANCE',
        'SYNTHETIC PERSON ALPHA', 'INV-2508', 'Client stipend', '40.00', 'Check',
        'CHK2508', 'Paid', 'SYN-2508', '4htu-nawa',
        NOW() - INTERVAL '2 days', TRUE, 'L2', 'dlt-SYN-2508'
    ),
    -- Second fiscal year, complete load.
    (
        '2024-06-15T00:00:00.000', '2024', '6', '100', 'GENERAL FUND',
        '10', 'SYNTHETIC DEPARTMENT', '5000', 'OFFICE SUPPLIES',
        'SYNTHETIC SUPPLY INC', 'INV-2401', 'Warehouse supplies', '42.50', 'Check',
        'CHK2401', 'Paid', 'SYN-2401', '4htu-nawa',
        NOW() - INTERVAL '2 days', TRUE, 'L4', 'dlt-SYN-2401'
    ),
    (
        '2024-06-15T00:00:00.000', '2024', '6', '100', 'GENERAL FUND',
        '10', 'SYNTHETIC DEPARTMENT', '5000', 'OFFICE SUPPLIES',
        'SYNTHETIC PERSON BETA', 'INV-2402', 'Fee refund', '-12.25', 'Check',
        'CHK2402', 'Paid', 'SYN-2402', '4htu-nawa',
        NOW() - INTERVAL '2 days', TRUE, 'L4', 'dlt-SYN-2402'
    );

RESET ROLE;

SET ROLE ml_transform;

-- A gold table that ml_api_ro must NOT be able to read. dbt creates gold.transaction_public.
CREATE TABLE gold.internal_audit (
    id INTEGER PRIMARY KEY,
    note TEXT
);
INSERT INTO gold.internal_audit VALUES (1, 'synthetic');

RESET ROLE;

SET ROLE ml_reference_loader;
CREATE TABLE reference.counties (
    county_id INTEGER PRIMARY KEY,
    county_name TEXT
);
INSERT INTO reference.counties
SELECT
    g AS county_id,
    'Synthetic county ' || g AS county_name
FROM GENERATE_SERIES(1, 87) AS g;
RESET ROLE;
