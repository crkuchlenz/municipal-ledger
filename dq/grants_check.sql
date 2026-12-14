-- grants_check.sql (READ-ONLY snippet, DQ draft Dec 13 2026)
-- Lead decision 2: silver is hidden from ml_api_ro only. ml_transform and internal analysts may read
-- silver; nothing in silver is ever public. Run as any role that can read catalogs.
-- Expected: every has_* result false for ml_api_ro and ml_grp_api_ro.
-- Same logic as tests/assert_api_role_has_no_silver_access.sql.

select rolname,
       has_schema_privilege(rolname, 'silver', 'USAGE')  as silver_usage,
       has_schema_privilege(rolname, 'silver', 'CREATE') as silver_create,
       has_schema_privilege(rolname, 'gold', 'USAGE')    as gold_usage
from pg_roles
where rolname in ('ml_api_ro', 'ml_grp_api_ro', 'ml_transform', 'ml_grp_transform')
order by rolname;

select grantee, table_schema, table_name, privilege_type
from information_schema.role_table_grants
where table_schema in ('silver', 'bronze')
  and grantee in ('ml_api_ro', 'ml_grp_api_ro', 'PUBLIC')
order by grantee, table_schema, table_name;
-- Expected: 0 rows.

-- Sketch only (Platform/DevOps owns grants; needs Charles's approval to apply anywhere):
--   REVOKE ALL ON SCHEMA silver FROM ml_grp_api_ro, ml_api_ro, PUBLIC;
--   REVOKE ALL ON ALL TABLES IN SCHEMA silver FROM ml_grp_api_ro, ml_api_ro, PUBLIC;
--   ALTER DEFAULT PRIVILEGES FOR ROLE ml_transform IN SCHEMA silver
--     REVOKE ALL ON TABLES FROM ml_grp_api_ro, PUBLIC;
