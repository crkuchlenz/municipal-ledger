-- platform/ci/check_grants.sql
-- Asserts the role boundaries on a platform database loaded with synthetic_fixture.sql.
-- Raises an exception (non-zero exit with ON_ERROR_STOP=1) on any violation.
DO $$
DECLARE
  problems text := '';
BEGIN
  IF NOT has_table_privilege('ml_api_ro', 'gold.transaction_public', 'SELECT') THEN
    problems := problems || ' ml_api_ro cannot read gold.transaction_public;';
  END IF;
  IF has_table_privilege('ml_api_ro', 'gold.internal_audit', 'SELECT') THEN
    problems := problems || ' ml_api_ro can read gold.internal_audit;';
  END IF;
  IF has_table_privilege('ml_api_ro', 'bronze.ramsey_expenditures', 'SELECT') THEN
    problems := problems || ' ml_api_ro can read bronze;';
  END IF;
  IF has_table_privilege('ml_api_ro', 'silver.transaction', 'SELECT') THEN
    problems := problems || ' ml_api_ro can read silver;';
  END IF;
  IF has_table_privilege('ml_api_ro', 'reference.counties', 'SELECT') THEN
    problems := problems || ' ml_api_ro can read reference;';
  END IF;
  IF NOT has_schema_privilege('ml_api_ro', 'gold', 'USAGE') THEN
    problems := problems || ' ml_api_ro lacks USAGE on gold;';
  END IF;
  IF NOT has_table_privilege('ml_transform', 'bronze.ramsey_expenditures', 'SELECT') THEN
    problems := problems || ' ml_transform cannot read bronze;';
  END IF;
  IF NOT has_table_privilege('ml_transform', 'reference.counties', 'SELECT') THEN
    problems := problems || ' ml_transform cannot read reference;';
  END IF;
  IF has_schema_privilege('ml_api_ro', 'extensions', 'USAGE') THEN
    problems := problems || ' ml_api_ro has USAGE on extensions (not granted until the API needs similarity());';
  END IF;
  IF problems <> '' THEN
    RAISE EXCEPTION 'grant check failed:%', problems;
  END IF;
  RAISE NOTICE 'grant check ok';
END
$$;
