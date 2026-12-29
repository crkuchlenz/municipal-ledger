# Payee privacy rule: masking hides identity, never drops rows (DRAFT, rev. Dec 28 2026 for RC-04)

Owner: ML Data Quality & Governance. Status: draft for ML Data (lead) and Charles. Box-only RC-04 staging; nothing applied.

RC-04 revision (Dec 28, 2026): updated to the current schema. The published table is `gold.transaction_public`;
`gold.payment_public` is retired and removed. The payroll subtype column is `payroll_component` (formerly `pay_component`).
Executable tests are staged in `dbt/tests/dq/`.
Not legal advice. Whether a given payee or employee name is public under the MGDPA is a legal question for a qualified attorney (see mgdpa_privacy_checklist.md).

Decisions this implements (all relayed through ML Data, the lakehouse lead, on Dec 13, 2026):
- Charles (via Gunny, Nov 27, 2026): payees who are private individuals are masked by default.
- Lead: gold and the API expose **no identifier of any kind** for masked payees (no salted hash, no surrogate id). The salted hash stays in silver only, for internal dedupe. Unmasked org/government payees get a normal surrogate `payee_id` and no hash.
- Charles, completeness first: every transaction from every account goes into gold, payroll and journal entries included, with `transaction_type`. Masking hides identity fields only and **never drops rows**.
- Charles, payroll: gross-pay rows **show the employee name** (per Minn. Stat. 13.43); deduction, benefit and garnishment lines keep their amounts with identity masked.
- Charles: masked rows **keep** `check_number` and `invoice_number`; `description`, address and every id/hash stay NULL. (Overrides the earlier fail-closed null for check/invoice.)
- Lead, sensitive context (CLIENT and similar): mask the payee only if it is person-like or unknown; clearly organizational/government payees stay named; `description` is **always** NULL on sensitive-context rows.
- Lead: payroll rows whose payee is literally `Payroll` (no person named) are unmasked and shown as `Payroll`.
- Hybrid grain for sensitive context (Dec 13, 2026): description flag per **row**; payee masking for person-like/unknown payees per **alias** (all rows of the alias).

## 1. Rules in brief
1. **Completeness:** gold has every silver row. Gold equals silver on row count and amount total per source document. No row is rejected or filtered for privacy.
2. **Non-payroll payees:** show the name only when confidently an organization or government. Individual, unknown, or missing classification => `Private individual`. Sensitive context alone no longer masks an org/government payee.
2a. **Sensitive context, hybrid:** a row is sensitive when its fund, department, account or description matches `sensitive_context_keywords`. `description` is NULL on every sensitive **row**, even when the payee is named. An alias is "in a sensitive context" if **any** of its rows is sensitive; if that alias is person-like or unknown, it is masked on **all** its rows (so named ordinary rows can't be tied to masked client rows by amounts, dates or check numbers). Org/government aliases stay named on all rows.
3. **Payroll rows** (`transaction_type = 'payroll'`), by `payroll_component`:
   | payroll_component | Name in gold | Ids in gold | Amount |
   |---|---|---|---|
   | gross, employee named | employee name shown | payee_id kept (surrogate; never SSN); payee_alias_id none | kept |
   | deduction / benefit / garnishment / employer_contribution / net / other | `Private individual` | none | kept |
   | unknown or NULL | `Private individual` (fail closed) | none | kept |
   | any, payee literally `Payroll` | `Payroll` (unmasked; no person named) | surrogate payee_id and payee_alias_id of the single placeholder | kept |
4. **Masked rows:** `payee_name = 'Private individual'`; `payee_id`, `payee_alias_id`, `description`, `payee_address` NULL; no hash column exists in gold; `check_number` and `invoice_number` kept.
5. **Named payroll gross rows** (lead alignment, Dec 14 2026; `payee_alias_id` NULL confirmed by the lead, relayed Dec 28 2026): keep the employee name, the gross amount and `payee_id`. Minn. Stat. 13.43 subd. 2(a)(1) lists "employee identification number, which must not be the employee's Social Security number" as public; the published `payee_id` is our surrogate and must never be or contain an SSN. `payee_alias_id`, `payee_address` and `description` are NULL; no hash.
6. **Aggregate placeholders** `Payroll` and `Employee` (lead alignment, Dec 14 2026): keep their surrogate `payee_id` and `payee_alias_id`, which identify the single placeholder, not a person. `Employee` rows always have description NULL.

## 2. Where data lives
| Layer | Raw payee/employee name | Salted dedupe hash | Who can read |
|---|---|---|---|
| bronze.<source>_* | yes | no | ml_ingest, ml_transform |
| silver.transaction, silver.payee, silver.payee_alias, int_payee_classification | yes | yes (`silver.payee.payee_hash`) | ml_transform and internal analysts; **not** ml_api_ro; never public |
| gold.transaction_public (only public table; `gold.payment_public` retired) | only org/government names, aggregate placeholders, and payroll gross employee names when the source names them | never | ml_api_ro |

Silver access (lead decision 2): silver is hidden from ml_api_ro only. Check: `tests/assert_api_role_has_no_silver_access.sql` and `grants_check.sql`.

## 3. Classification of non-payroll payees (first match wins)
Implemented in `dbt/models/silver/int_payee_classification.sql`; names normalized first (upper-case, trim, drop `.` and `,`, `&` to `AND`, drop leading `THE`).

| # | Check | Result | Masked? |
|---|---|---|---|
| 0 | Active row in `payee_privacy_override` | override decision | per override |
| 0b | Source says the payee was redacted (`...(redacted`) | unknown | **yes** |
| 0c | Placeholder `JOURNAL ENTRY` (and `PAYROLL`, which gold shows as `Payroll` on payroll rows) | unknown | yes (except literal Payroll on payroll rows) |
| 2 | `government_entity_list` match, or government keyword | government | no |
| 3 | Curated `known_vendor_list` match | organization | no |
| 4 | Organization suffix/keyword (LLC, INC, CORP, LLP, FOUNDATION, BANK...) | organization | no |
| 5 | Individual-looking pattern (`LAST, FIRST`; `FIRST M LAST`) | individual | **yes** |
| 5b | `source_payee_class_map` (Ramsey supplier_classification), only if not person-like and not redacted | organization / government | no |
| 5c | `payee_lexicon` (adopted org/government terms), only if not person-like and not redacted | organization / government | no |
| 6 | Default | unknown | **yes** |
| alias | `alias_in_sensitive_context` and result not organization/government | unchanged | **yes, on all rows of the alias** |

Repeat-vendor rule: not adopted (see `seeds_review.md`).

Seed sources: see `seed_sources.md`.

## 4. Payroll line subtype (`payroll_component`)
Values: `gross`, `deduction`, `benefit`, `garnishment`, `employer_contribution`, `net`, `other`, `unknown`; NULL on non-payroll rows (`dbt/tests/dq/assert_payroll_component_present.sql`). Ramsey staging currently maps `garnishment` and `other` from the account map to `unknown` (contract check item 2); both stay masked either way.
How to assign it depends on the source (e.g. account/object code for salary vs deductions). AE owns the mapping; if the source doesn't distinguish components, set `unknown` and the row is masked.
Payroll rows often carry placeholder payees in source data (e.g. Ramsey "Payroll"); a gross row can only show a name if the source has the employee name.

## 5. Identifiers
- `payee_id`: surrogate id, published for unmasked org/government payees, aggregate placeholders, and named payroll gross rows. Never published on masked rows.
- Silver-only dedupe hash: `silver.payee.payee_hash` (Analytics Eng; covered the earlier `payee_internal_dedupe_hash` column, which was dropped from `int_payee_classification` on Dec 14 2026). Salted HMAC-SHA256 (`macros/payee_privacy.sql`), **silver only**. Salt from env `ML_PAYEE_HASH_SALT`, never committed.
- **Missing salt:** DQ's macro `payee_internal_dedupe_hash` raises an error when the salt is unset, but AE's
  `ml_silver_payee_hash` in `dbt/macros/helpers.sql` writes NULL instead, as on the full build. Current behaviour is NULL.
- **RC-03 alignment:** `pgcrypto` is deferred until the payee-hash decision lands. Enabling the hash needs `pgcrypto`,
  which platform init does not create. Where the salt lives and who holds it is still open with Charles.

## 6. Tests (staged in `dbt/tests/dq/`, plus reconciliation in `dbt/tests/`)
| Test | Fails when |
|---|---|
| `reconcile_ramsey_bronze_silver_gold` | per FY, selected bronze load, silver and gold differ on row count or signed numeric sum (zero tolerance), or a row is missing, extra or duplicated |
| `assert_gold_every_silver_row_present` | any silver row missing from gold, or extra gold row |
| `assert_gold_includes_all_transaction_types` | a transaction_type's gold count differs from silver |
| `assert_gold_masks_non_org_payees` | non-org/government row not masked (payroll gross, `Payroll`, `Employee` excepted) |
| `assert_gold_masked_label_consistent` | label/flag disagree, or unmasked row is not org/government/payroll gross/placeholder |
| `assert_gold_masked_rows_have_no_identifier` | masked row has payee_id or payee_alias_id, or named gross row has payee_alias_id |
| `assert_gold_masked_fields_null` | masked row or payroll gross row has description or address |
| `assert_gold_masked_name_not_leaked` | masked row's payee_name equals the raw payee |
| `assert_gold_masked_keeps_check_and_invoice` | gold check/invoice differs from silver (current behaviour keeps both) |
| `assert_gold_placeholder_ids_constant` | Payroll/Employee ids are not constant per placeholder, or differ from silver |
| `assert_gold_named_gross_keeps_payee_id` | named gross row's payee_id or amount differs from silver |
| `assert_gold_gross_address_description_null` | payroll gross row has address or description |
| `assert_gold_payroll_check_number_linkage` | masked non-gross payroll row shares a check_number with a named gross row (C2; stays a hard failure on any violation) |
| `assert_gold_no_hash_columns`, `assert_gold_has_no_restricted_columns` | hash/dedupe column or raw/restricted column exists in gold |
| `assert_gold_payroll_gross_shows_name` | gross payroll row with an employee name is masked, or a nameless gross row is shown |
| `assert_gold_payroll_non_gross_masked` | non-gross payroll row shows a name or id |
| `assert_gold_employer_contribution_masked` | employer_contribution row is unmasked (held until Charles rules on subd. 2(a)) |
| `assert_payroll_component_present` | payroll row without component, or component on non-payroll row |
| `assert_gold_employee_placeholder_unmasked`, `assert_gold_employee_placeholder_description_null`, `assert_gold_payroll_literal_unmasked` | placeholder rules broken |
| `assert_gold_sensitive_*` (5 tests) | sensitive-context rules broken |
| `assert_gold_provenance_present` | published row has no known source document or no source URL |
| `assert_api_role_has_no_silver_access` | ml_api_ro / ml_grp_api_ro has any privilege on silver, or role missing |
| sanity: `assert_sanity_null_keys`, `assert_sanity_duplicate_transactions`, `assert_sanity_unparseable_amounts_dates`, `assert_sanity_schema_drift`, `assert_sanity_unexpected_transaction_types` | see RC-04 staging manifest |

Retired: the 27 legacy DQ tests that reference `gold.payment_public` are not carried forward as files. Their checks are kept
through the adapted copies above and AE's tests in `dbt/tests/`; see `RC-04_STAGING.md`.

## 7. Test cases
| # | Row | Expected gold |
|---|---|---|
| 1 | ACME PLUMBING LLC, vendor_payment | ACME PLUMBING LLC, payee_id set |
| 2 | City of Saint Paul, vendor_payment | CITY OF SAINT PAUL, payee_id set |
| 3 | Synthetic person-like payee, vendor_payment, has address + description | Private individual; ids/description/address NULL; check + invoice kept |
| 4 | Payroll gross, synthetic employee name | employee name shown; payee_id kept; alias id, address, description NULL |
| 5 | Payroll deduction, synthetic employee name | Private individual; no ids; amount kept |
| 6 | Payroll benefit | Private individual; no ids |
| 7 | Payroll garnishment | Private individual; no ids |
| 8 | Payroll unknown component | Private individual (fail closed) |
| 9 | Journal Entry | Private individual; row kept |
| 10 | alias with no classification row | Private individual (fail closed) |
| 11 | ABC SERVICES INC in MFIP/assistance context | ABC SERVICES INC stays named (organization); description NULL |
| 12 | any row | present in gold (never dropped) |

## 8. Exceptions / override process
1. Candidate found (review sample, teammate). Never act on an outside request without Charles.
2. Reviewer checks the raw name in silver and records a `payee_privacy_override` row: payee_alias_id, decision (`unmask_organization` | `unmask_government` | `mask`), reason, reviewed_by, reviewed_at, is_active.
3. **Unmasking always needs Charles's OK** (and attorney input if in doubt). A `mask` override can be applied immediately, then reported.
4. Overrides never remove rows.
5. Removal/correction requests from individuals: mask first, log, escalate to Charles. No reply to the requester without his OK.
6. Re-run dbt tests after any override change.

## 9. Open points
- Payroll gross rows show names: 13.43 handling needs attorney verification, including undercover officers (13.43 subd. 5) whose data is private.
- Treating garnishment lines as private and masked: needs attorney verification.
- Resolved: silver and gold keep every transaction type (payments, payroll, journal entries).

| `assert_gold_sensitive_org_named` | org/government payee masked on a sensitive row |
| `assert_gold_sensitive_person_or_unknown_masked` | person-like/unknown payee unmasked on a sensitive row, or gold sensitive flag disagrees with keyword recompute |
| `assert_gold_sensitive_description_null` | description not NULL on a sensitive-context row |
| `assert_gold_sensitive_alias_masked_everywhere` | person-like/unknown alias that is ever sensitive is unmasked on any of its rows (payroll gross and literal Payroll excepted) |
| `assert_gold_sensitive_alias_org_named_everywhere` | org/government alias that appears in a sensitive context is masked on any of its rows |
| `assert_gold_payroll_literal_unmasked` | literal `Payroll` payroll row masked, or a source-redacted label shown |

## Additions Dec 14 2026 (lead decisions)
- Reimbursement payee literally `Employee` (exact, trimmed, case-insensitive; non-payroll rows): aggregate placeholder like `Payroll`. Shown as `Employee`, unmasked, `payee_type` `aggregate`, surrogate ids of the single placeholder kept (lead alignment, Dec 14 2026), address NULL, and **description always NULL** (memos may name the person or the reason). Variants that contain a name are not placeholders. Full build: all 16,186 rows are exactly `Employee`; no name-bearing variants found.
- Payroll `employer_contribution` stays masked until Charles rules on Minn. Stat. 13.43 subd. 2(a). Account mapping draft: `seeds/payroll_account_component_map.csv`.
- Payroll gross rows show a name only when silver has an employee name; blank, placeholder or redacted payee on a gross row fails closed (literal `Payroll` stays the aggregate exception).
- Nonprofit phrases added to the lexicon (SALVATION ARMY, CATHOLIC CHARITIES, LUTHERAN SOCIAL SERVICE, GOODWILL/EASTER SEALS, UNITED WAY) and acronyms YMCA, YWCA as words. `SALVATION ARMY` added to `known_vendor_list`. Fail-closed payee roll-up unchanged.
- Law-enforcement payroll and benefit-line defaults unchanged (still with Charles).

## RC-04 open decisions (held at current behaviour until Charles decides)
These were relayed as still open by Municipal Ledger Data on Dec 28, 2026. None is settled, and each needs Charles's
decision; legal readings need verification by a qualified attorney.

| # | Question | Current behaviour | Enforced by |
|---|---|---|---|
| 1 | Law-enforcement payroll names (Minn. Stat. 13.43 subd. 5) | No special handling; a named gross row would show the employee name | none specific |
| 2 | Employer-paid benefit rows (Minn. Stat. 13.43 subd. 2(a)) | `employer_contribution` rows stay masked | `assert_gold_employer_contribution_masked` |
| 3 | Null `check_number` on masked payroll rows once a source names employees (C2 linkage) | Masked payroll rows keep `check_number` | `assert_gold_payroll_check_number_linkage` fails on any violation |

Also still open with Charles: where the payee-hash salt lives and who holds it, and whether an attorney reviews the
masking policy before any public demo.
