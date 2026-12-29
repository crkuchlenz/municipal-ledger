# Municipal Ledger: roadmap to a first public transactions API

STATUS (America/Chicago, Fri Nov 27, 2026, ~9:46 PM): Partial machine read only.
One read-only `ls` of `~/prj-municipal-ledger` on crkuchlenz-mint succeeded; `git status`
then reported no `.git`. A follow-up tree and file-read Shell were **not approved**,
so this draft stops there. No emails sent, no docker started, no files modified on
Charles's machine, no secret values printed. Workspace copies of repo excerpts were
not made.

## 1. Current state (verified vs blocked)

Verified from top-level `ls` only:
- Path exists: `~/prj-municipal-ledger` (owner `charles`). Root mtime Aug 26, 2026.
- Dirs: `.cursor`, `data`, `docs`, `lib`, `pipelines`, `tests`, `.venv`, `.pytest_cache`.
- Files: `docker-compose.yml` (440 B, Aug 18), `.env` (1293 B), `.env.example` (1491 B),
  `.gitignore` (73 B), `pytest.ini` (24 B), `requirements.txt` (109 B).
- **No `.git` directory.** `git status` returned `fatal: not a git repository`.
  Branch, last-30 log, and uncommitted-change summary are therefore N/A unless the
  repo lives elsewhere or git metadata was never initialized / was removed.
- No top-level `README*` in the `ls` output.

Blocked (need another approved read): file contents; docs including
`docs/platform.md` and `docs/research/county_access_matrix.csv`; pipeline code
(`pipelines/mn_counties`, `county_access_survey`, `mgdpa_requests`); PDF extraction
skill; existing DB schemas/models; test inventory; docker-compose services;
dependency list; `.env` **key names** (file exists; values must not be printed);
`send_log.csv`; SMTP 535 root cause; request-tracking state.

Gunny claims (unverified until files are read): MGDPA SMTP via PrivateEmail
(Namecheap); `send_log.csv` From/Reply-To `reply@municipalledger.org`, BCC
`charles.kuchlenz@municipalledger.org`.

Constraints already decided: org is not incorporated and has no fiscal sponsor;
MGDPA re-run stays **draft-only** until Charles explicitly approves a send;
private-individual payees are **masked by default**; first milestone is a public
API **demo of 1–2 counties** for funders; Charles is in DC Nov 30–Dec 4, so near-term
work stays light.

## 2. Ingestion order [HYPOTHESIS — matrix counts still blocked]

Until `county_access_matrix.csv` is read, channel counts and the 1–2 demo
counties cannot be chosen from evidence. Proposed order, to be rewritten from
the real matrix:

1. Classify any remaining `unknown` channels (research only; cheap).
2. Portals / CSV / machine-readable exports first (one dlt source per platform
   vendor, not per county). These should supply the 1–2 demo counties: structured,
   no MGDPA send required, fastest path to a funder-facing API.
3. PDF warrant/check registers next, using the existing PDF extraction skill.
4. MGDPA-response intake last (mixed formats; depends on a later, approved send).

Demo-county rule once the matrix is readable: prefer 1–2 counties with a public
portal or CSV export, a clearly documented URL, and (if possible) a recent complete
period. Do not pick request-only counties for the Nov 30–Dec 4 demo window.

## 3. MGDPA requests: 535 diagnosis + safe re-run (draft-only)

Diagnosis [BLOCKED — code/config not opened]. SMTP 535 = authentication rejected.
When access is re-approved, check **key names and presence only** (never values):
(a) auth username vs From (`reply@municipalledger.org` if Gunny is right);
(b) host/port/TLS (confirm or refute `mail.privateemail.com`, 465 SSL vs 587 STARTTLS);
(c) how env vars are loaded (`.env` vs compose vs shell) and whether the send path
reads the same keys `.env.example` documents; (d) From/Envelope-From mismatch;
(e) empty or rotated password key. Do **not** attempt a live SMTP login in this
pass. Record June 2026 failure text from logs/`send_log.csv` if present.

Safe re-run design (do not implement a send path now; MGDPA stays draft-only):
- Default `dry-run`. A real send requires `--send`, `--batch <id>`, and Charles's
  explicit approval of a printed manifest (`--approve <manifest_sha256>`).
- `request_log` with UNIQUE `(government_unit_id, request_type, period)` and a
  transactional `drafted → sending` lock before any SMTP call, so a crash or rerun
  cannot double-email a county. Rows left in `sending` need manual resolution.
- Seed `request_log` from any existing `send_log.csv` / failure records first.
- Preflight: SMTP auth/connect check with no message (only after Charles asks).
- Rate limit: ≤10 messages/batch, 30–60s spacing, stop-on-first-failure.
- Track responses (Message-ID, reply-to tag, MGDPA deadline) but do not send
  follow-ups until approved.

## 4. Normalized schema (Postgres 16, proposal)

Private-individual payees are masked by default (`payee_kind='individual'` ⇒
`is_suppressed=true` until a reviewed exception). Public API never returns a
suppressed name; aggregates may still include the amount. Raw names stay in a
non-public schema. Not legal advice; confirm MGDPA (Minn. Stat. ch. 13) edge
cases with counsel.

```sql
CREATE SCHEMA ml;

CREATE TABLE ml.government_unit (
  government_unit_id bigserial PRIMARY KEY,
  name text NOT NULL,
  unit_type text NOT NULL CHECK (unit_type IN
    ('county','city','township','school_district','special_district','other')),
  state char(2) NOT NULL DEFAULT 'MN',
  fips text, osa_entity_id text,
  parent_unit_id bigint REFERENCES ml.government_unit,
  access_channel text,
  UNIQUE (state, unit_type, name)
);

CREATE TABLE ml.ingestion_run (
  ingestion_run_id bigserial PRIMARY KEY,
  pipeline text NOT NULL, code_version text,
  started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
  status text NOT NULL DEFAULT 'running',
  rows_read int, rows_loaded int, rows_rejected int, notes jsonb
);

CREATE TABLE ml.source_document (
  source_document_id bigserial PRIMARY KEY,
  government_unit_id bigint NOT NULL REFERENCES ml.government_unit,
  ingestion_run_id bigint REFERENCES ml.ingestion_run,
  channel text NOT NULL CHECK (channel IN
    ('portal','csv_export','pdf_warrant_list','mgdpa_response','other')),
  source_url text, request_id bigint, retrieved_at timestamptz NOT NULL,
  sha256 text NOT NULL, storage_uri text NOT NULL, mime_type text,
  period_start date, period_end date, license_note text,
  UNIQUE (government_unit_id, sha256)
);

CREATE TABLE ml.fund (
  fund_id bigserial PRIMARY KEY,
  government_unit_id bigint NOT NULL REFERENCES ml.government_unit,
  source_code text, name text NOT NULL, ucoa_fund_code text,
  UNIQUE (government_unit_id, source_code, name)
);
CREATE TABLE ml.department (
  department_id bigserial PRIMARY KEY,
  government_unit_id bigint NOT NULL REFERENCES ml.government_unit,
  source_code text, name text NOT NULL,
  UNIQUE (government_unit_id, source_code, name)
);
CREATE TABLE ml.account (
  account_id bigserial PRIMARY KEY,
  government_unit_id bigint NOT NULL REFERENCES ml.government_unit,
  source_code text, name text NOT NULL,
  ucoa_code text,  -- nullable until mapped; never overwrite raw local codes
  mapping_status text NOT NULL DEFAULT 'unmapped'
    CHECK (mapping_status IN ('unmapped','auto','reviewed')),
  UNIQUE (government_unit_id, source_code, name)
);

CREATE TABLE ml.payee (
  payee_id bigserial PRIMARY KEY,
  canonical_name text NOT NULL,
  payee_kind text NOT NULL DEFAULT 'unknown'
    CHECK (payee_kind IN ('organization','government','individual','unknown')),
  is_suppressed boolean NOT NULL DEFAULT false,
  ein text, created_at timestamptz DEFAULT now()
);
-- Trigger / app rule: new individual payees default is_suppressed = true.

CREATE TABLE ml.payee_alias (
  payee_alias_id bigserial PRIMARY KEY,
  government_unit_id bigint REFERENCES ml.government_unit,
  raw_name text NOT NULL, normalized_name text NOT NULL,
  payee_id bigint REFERENCES ml.payee,
  match_method text, match_confidence numeric(3,2),
  UNIQUE (government_unit_id, raw_name)
);

CREATE TABLE ml.payment (
  payment_id bigserial PRIMARY KEY,
  government_unit_id bigint NOT NULL REFERENCES ml.government_unit,
  source_document_id bigint NOT NULL REFERENCES ml.source_document,
  ingestion_run_id bigint NOT NULL REFERENCES ml.ingestion_run,
  source_row_ref text NOT NULL,
  payment_date date, check_number text, payment_method text,
  payee_alias_id bigint REFERENCES ml.payee_alias,
  payee_id bigint REFERENCES ml.payee,
  payee_raw text NOT NULL,          -- non-public when payee is suppressed
  fund_id bigint REFERENCES ml.fund,
  department_id bigint REFERENCES ml.department,
  account_id bigint REFERENCES ml.account,
  amount numeric(14,2) NOT NULL, currency char(3) NOT NULL DEFAULT 'USD',
  description text, invoice_number text,
  parse_confidence numeric(3,2),
  dq_flags text[] NOT NULL DEFAULT '{}',
  record_hash text NOT NULL,
  UNIQUE (source_document_id, source_row_ref),
  UNIQUE (government_unit_id, record_hash)
);
CREATE INDEX ON ml.payment (government_unit_id, payment_date);
CREATE INDEX ON ml.payment (payee_id);

CREATE TABLE ml.request_log (
  request_id bigserial PRIMARY KEY,
  government_unit_id bigint NOT NULL REFERENCES ml.government_unit,
  batch_id text NOT NULL,
  request_type text NOT NULL, period text NOT NULL,
  status text NOT NULL DEFAULT 'drafted',
  message_id text, attempts int NOT NULL DEFAULT 0,
  last_error text, approved_at timestamptz, sent_at timestamptz, due_at timestamptz,
  UNIQUE (government_unit_id, request_type, period)
);
```

UCOA/MN OSA: keep local fund/department/account codes; map to UCOA in a nullable
column. Confirm current OSA UCOA codes before treating the mapping as required
for the demo. Assumption: demo can ship with raw local codes + `unmapped`.

## 5. DQ checks (per ingestion_run; hard fails block publish)

Hard: non-null date/amount/payee_raw; amount parses; date inside document period;
no duplicate `(source_document_id, source_row_ref)`; document sha256 dedupe; PDF
footer total equals line sum when a total exists.
Soft/flag: unmapped account; low payee-match confidence; negative amounts
(voids/refunds); outliers; month gaps; check-number gaps/dupes; individual-looking
names (force review / suppress); cross-source duplicates.

## 6. API design sketch (demo-sized)

Read-only `/v1`, OpenAPI, served from published views (not raw tables).
Suppressed payees: public `payee_name` is `null` or `"Redacted"`; amount and
agency remain visible. No bulk dump of raw/suppressed names.

- `GET /v1/government-units`, `GET /v1/government-units/{id}`
- `GET /v1/payments` filters: unit_id, date_from/date_to, payee_id, fund,
  department, account/ucoa_code, amount_min/max, source_channel
- `GET /v1/payments/{id}` (provenance + dq_flags; redacted payee if suppressed)
- `GET /v1/payees` (organizations/governments only, or redacted individuals)
- `GET /v1/aggregates?group_by=unit|payee|ucoa|month`

Pagination: keyset cursor on `(payment_date, payment_id)`, `limit` ≤ 1000.
Bulk (post-demo): nightly per-unit CSV/Parquet with checksums. Stack (assumption):
FastAPI + Postgres views. Demo can be a single-process app + the Compose Postgres.

## 7. Open questions

1. Where is the git history (no `.git` in this tree)? Is another clone the source of truth?
2. Confirm SMTP provider/mailbox and whether PrivateEmail basic auth is still enabled
   (no live login until Charles asks).
3. After the matrix is read: which 1–2 portal/CSV counties are the demo set?
4. Is raw local chart-of-accounts enough for the funder demo, or is UCOA mapping required?
5. Any existing published or scraped transaction files already under `data/` that can
   short-circuit a live scrape for the demo?

## 8. Next 3 steps (light, aimed at a 1–2 county API demo)

Charles is in DC Nov 30–Dec 4; these are read/design or small local-dev steps, not a
send and not a full ingest of 87 counties.

1. Re-approve a short read-only pass so the matrix, `docs/platform.md`,
   `mgdpa_requests` (keys only), `send_log.csv`, PDF skill, `data/`, docker-compose,
   and requirements can be copied to `/workspace/municipal-ledger/` and this draft
   can be rewritten from real counts. Pick the 1–2 demo counties from that matrix.
2. Apply the schema above in the existing local Postgres (do not start docker unless
   Charles asks) and load a small fixture or already-downloaded file for those
   counties, with individual payees masked.
3. Stand up a minimal read-only `/v1/payments` + `/v1/government-units` demo against
   that data (OpenAPI, keyset pagination, redaction). Keep MGDPA work draft-only:
   at most add `request_log` and a dry-run path; no sends.
