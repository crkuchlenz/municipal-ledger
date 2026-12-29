# Proposed change: dlt credentials per pipeline (DRAFT, not applied)

Lead decision: shared `DESTINATION__POSTGRES__CREDENTIALS__*` -> `ml_ingest` (bronze).
`mn_counties` and `county_access_survey` -> dedicated `ml_reference_loader` (write on `reference` only).
No admin credentials in any pipeline. Apply only after Charles OKs the machine step.

## How the snapshot builds pipelines
- `pipelines/mn_counties/run.py`: `dlt.pipeline(pipeline_name="mn_counties", destination=args.destination, dataset_name=...)`,
  destination name from `DLT_DESTINATION` (default `postgres`), dataset default `reference`. Resource uses `write_disposition="merge"`.
- `pipelines/county_access_survey/run.py`: `dlt.pipeline(pipeline_name="county_access_survey", destination=args.destination, dataset_name=...)`,
  dataset default `reference`, `write_disposition="merge"`.
- `pipelines/county_access_survey/source.py`: `load_counties_from_postgres()` reads `reference.counties` with psycopg2,
  using `os.getenv("DESTINATION__POSTGRES__CREDENTIALS__*")` directly (not dlt config).
- No `.dlt/config.toml` or `.dlt/secrets.toml` in the snapshot. Pipelines rely on env vars exported from `.env`
  (`set -a && source .env && set +a`, per docs).

## Scoping mechanism: pipeline-name-prefixed env keys (dlt 1.27.2, verified on the box)
dlt looks up config first under the pipeline name, then without it. With `pipeline_name="mn_counties"`,
`MN_COUNTIES__DESTINATION__POSTGRES__CREDENTIALS__USERNAME` wins over `DESTINATION__POSTGRES__CREDENTIALS__USERNAME`.
Verified with dlt 1.27.2 (the version in requirements.txt) against the draft Postgres: see README test notes.
The `.dlt/secrets.toml` form `[mn_counties.destination.postgres.credentials]` also worked in a box test, but the
env form needs no new file and matches how the repo already passes credentials.

## 1. Local .env (git-ignored): value changes
```diff
--- a/.env
+++ b/.env
@@ shared dlt destination credentials -> ml_ingest
-DESTINATION__POSTGRES__CREDENTIALS__USERNAME=...
-DESTINATION__POSTGRES__CREDENTIALS__PASSWORD=...
+DESTINATION__POSTGRES__CREDENTIALS__PORT=5433
+DESTINATION__POSTGRES__CREDENTIALS__USERNAME=ml_ingest
+DESTINATION__POSTGRES__CREDENTIALS__PASSWORD=<value of ML_INGEST_PASSWORD>
@@ new: pipeline-scoped credentials for the reference pipelines
+MN_COUNTIES__DESTINATION__POSTGRES__CREDENTIALS__USERNAME=ml_reference_loader
+MN_COUNTIES__DESTINATION__POSTGRES__CREDENTIALS__PASSWORD=<value of ML_REFERENCE_LOADER_PASSWORD>
+COUNTY_ACCESS_SURVEY__DESTINATION__POSTGRES__CREDENTIALS__USERNAME=ml_reference_loader
+COUNTY_ACCESS_SURVEY__DESTINATION__POSTGRES__CREDENTIALS__PASSWORD=<value of ML_REFERENCE_LOADER_PASSWORD>
```
(Existing values shown as `...` on purpose.) HOST and DATABASE stay as they are.

## 2. Code change: county_access_survey read path
Needed because `source.py` reads the shared keys directly with psycopg2, so dlt scoping does not apply there.
It also removes the hardcoded default admin user/password.
```diff
--- a/pipelines/county_access_survey/source.py
+++ b/pipelines/county_access_survey/source.py
@@ -10,13 +10,25 @@
 from lib.county_access.survey import CountyAccessSurvey, CountyInput
 
 
+# Pipeline-scoped dlt keys for county_access_survey, falling back to the shared keys.
+_PG_PREFIX = "COUNTY_ACCESS_SURVEY__DESTINATION__POSTGRES__CREDENTIALS__"
+
+
+def _pg_env(name: str, default: str) -> str:
+    scoped = os.getenv(_PG_PREFIX + name)
+    if scoped:
+        return scoped
+    return os.getenv("DESTINATION__POSTGRES__CREDENTIALS__" + name, default)
+
+
 def _pg_connection_kwargs() -> dict[str, Any]:
     return {
-        "host": os.getenv("DESTINATION__POSTGRES__CREDENTIALS__HOST", "localhost"),
-        "port": int(os.getenv("DESTINATION__POSTGRES__CREDENTIALS__PORT", "5433")),
-        "dbname": os.getenv("DESTINATION__POSTGRES__CREDENTIALS__DATABASE", "municipal_ledger"),
-        "user": os.getenv("DESTINATION__POSTGRES__CREDENTIALS__USERNAME", "municipal_ledger"),
-        "password": os.getenv("DESTINATION__POSTGRES__CREDENTIALS__PASSWORD", "municipal_ledger"),
+        "host": _pg_env("HOST", "localhost"),
+        "port": int(_pg_env("PORT", "5433")),
+        "dbname": _pg_env("DATABASE", "municipal_ledger"),
+        "user": _pg_env("USERNAME", "ml_reference_loader"),
+        # No default password: credentials must come from the environment.
+        "password": _pg_env("PASSWORD", ""),
     }
```
`mn_counties` needs no code change.

## Notes
- Both reference pipelines use `write_disposition="merge"`. dlt then creates a `reference_staging` schema,
  which needs CREATE on the database. The init SQL now pre-creates `reference_staging` and grants
  `ml_grp_reference_loader` USAGE+CREATE there, so the loader does not get database CREATE.
- If the scoped keys are missing, dlt falls back to the shared keys (`ml_ingest`) and the load fails with
  "permission denied for schema reference" (tested). That is a safe failure, not a silent admin fallback.
- Existing `reference` tables created earlier by the admin user are not owned by `ml_reference_loader`.
  dlt merge can need to ALTER tables it does not own. If existing `reference.counties` /
  `reference.county_access_survey` exist, the admin may need to reassign ownership (decision for the lead).
