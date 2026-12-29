-- Ported from dq/tests/assert_api_role_has_no_silver_access.sql (DQ-owned) for RC-04.
-- HARD FAIL (access): ml_api_ro (and its group ml_grp_api_ro) must have no privilege on the silver schema
-- or on any table in it. Silver is hidden from ml_api_ro only; ml_transform and internal analysts may read it.
-- If a role does not exist in this database the test reports it, so a missing role is not mistaken for a pass.
with roles as (
    select r.rolname
    from pg_roles as r
    where r.rolname in ('ml_api_ro', 'ml_grp_api_ro')
),

missing as (
    select 'role_missing: ' || x.rolname as problem
    from (values ('ml_api_ro'), ('ml_grp_api_ro')) as x (rolname)
    where not exists (
        select 1 from roles
        where roles.rolname = x.rolname
    )
),

schema_privs as (
    select roles.rolname || ' has ' || p.priv || ' on schema silver' as problem
    from roles
    cross join (values ('USAGE'), ('CREATE')) as p (priv)
    where has_schema_privilege(roles.rolname, 'silver', p.priv)
),

table_privs as (
    select roles.rolname || ' has ' || p.priv || ' on silver.' || c.relname as problem
    from roles
    cross join pg_class as c
    inner join pg_namespace as n on c.relnamespace = n.oid and n.nspname = 'silver'
    cross join
        (values ('SELECT'), ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'), ('REFERENCES'), ('TRIGGER')) as p (priv)
    where
        c.relkind in ('r', 'v', 'm', 'p', 'f')
        and has_table_privilege(roles.rolname, c.oid, p.priv)
)

select problem from missing
union all
select problem from schema_privs
union all
select problem from table_privs
