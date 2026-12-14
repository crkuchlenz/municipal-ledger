# Payee privacy rule: masking hides identity, never drops rows (DRAFT, rev. Dec 13 2026)

Owner: ML Data Quality & Governance. Status: draft for ML Data (lead) and Charles. Box-only; nothing applied.
Not legal advice. Whether a given payee or employee name is public under the MGDPA is a legal question for a qualified attorney (see mgdpa_privacy_checklist.md).

Decisions this implements (all relayed through ML Data, the lakehouse lead, on Dec 13, 2026):
- Charles (via Gunny, Nov 27, 2026): payees who are private individuals are masked by default.
- Lead: gold and the API expose **no identifier of any kind** for masked payees (no salted hash, no surrogate id). The salted hash stays in silver only, for internal dedupe. Unmasked org/government payees get a normal surrogate `payee_id` and no hash.
- Charles, completeness first: every transaction from every account goes into gold, payroll and journal entries included, with `transaction_type`. Masking hides identity fields only and **never drops rows**.
- Charles, payroll: gross-pay rows **show the employee name** (per Minn. Stat. 13.43); deduction, benefit and garnishment lines keep their amounts with identity masked.
- Charles: masked rows **keep** `check_number` and `invoice_number`; `description`, address and every id/hash stay NULL. (Overrides the earlier fail-closed null for check/invoice.)

## 1. Rules in brief
1. **Completeness:** gold has every silver row. Gold equals silver on row count and amount total per source document. No row is rejected or filtered for privacy.
2. **Non-payroll payees:** show the name only when confidently an organization or government. Individual, unknown, sensitive context, or missing classification => `Private individual`.
3. **Payroll rows** (`transaction_type = 'payroll'`), by `pay_component`:
   | pay_component | Name in gold | Ids in gold | Amount |
   |---|---|---|---|
   | gross | employee name shown | none | kept |
   | deduction / benefit / garnishment / other | `Private individual` | none | kept |
   | unknown or NULL | `Private individual` (fail closed) | none | kept |
4. **Masked rows:** `payee_name = 'Private individual'`; `payee_id`, `payee_alias_id`, `description`, `payee_address` NULL; no hash column exists in gold; `check_number` and `invoice_number` kept.
5. **Payroll gross rows:** name shown, but `payee_id`, `payee_alias_id`, address, description NULL and no hash, so rows can't be linked by id. (The name itself links them; that's the point of showing it.)

## 2. Where data lives
| Layer | Raw payee/employee name | Salted dedupe hash | Who can read |
|---|---|---|---|
| bronze.<source>_* | yes | no | ml_ingest, ml_transform |
| silver.transaction, silver.payee, silver.payee_alias, int_payee_classification | yes | yes (`payee_internal_dedupe_hash`) | ml_transform and internal analysts; **not** ml_api_ro; never public |
| gold.payment_public | only org/government names and payroll gross employee names | never | ml_api_ro |

Silver access (lead decision 2): silver is hidden from ml_api_ro only. Check: `tests/assert_api_role_has_no_silver_access.sql` and `grants_check.sql`.

## 3. Classification of non-payroll payees (first match wins)
Implemented in `models/intermediate/int_payee_classification.sql`; names normalized first (upper-case, trim, drop `.` and `,`, `&` to `AND`, drop leading `THE`).

| # | Check | Result | Masked? |
|---|---|---|---|
| 0 | Active row in `payee_privacy_override` | override decision | per override |
| 1 | Sensitive context (`sensitive_context_keywords`: assistance, welfare, MFIP, foster, child support, refund, jury, restitution...) | unknown | **yes** |
| 2 | `government_entity_list` match, or government keyword | government | no |
| 3 | Curated `known_vendor_list` match | organization | no |
| 4 | Organization suffix/keyword (LLC, INC, CORP, LLP, FOUNDATION, BANK...) | organization | no |
| 5 | Individual-looking pattern (`LAST, FIRST`; `FIRST M LAST`) | individual | **yes** |
| 6 | Default | unknown | **yes** |

Seed sources: see `seed_sources.md`.

## 4. Payroll line subtype (`pay_component`)
Values: `gross`, `deduction`, `benefit`, `garnishment`, `other`, `unknown`; NULL on non-payroll rows (`assert_payroll_component_present.sql`).
How to assign it depends on the source (e.g. account/object code for salary vs deductions). AE owns the mapping; if the source doesn't distinguish components, set `unknown` and the row is masked.
Payroll rows often carry placeholder payees in source data (e.g. Ramsey "Payroll"); a gross row can only show a name if the source has the employee name.

## 5. Identifiers
- `payee_id`: surrogate id, published only for unmasked org/government payees.
- `payee_internal_dedupe_hash`: salted HMAC-SHA256 of the normalized name (`macros/payee_privacy.sql`), **silver only**. Salt from env `ML_PAYEE_HASH_SALT`, never committed; build fails if unset.

## 6. Tests (in tests/)
| Test | Fails when |
|---|---|
| `assert_gold_every_silver_row_present` | any silver row missing from gold, or extra gold row |
| `assert_gold_includes_all_transaction_types` | a transaction_type's gold count differs from silver |
| `reconcile_silver_gold_rows_and_totals` | gold != silver row count or amount total per source document |
| `assert_reject_reason_not_privacy_related` | a bronze->silver reject reason is privacy-related |
| `assert_gold_masks_non_org_payees` | non-org/government row not masked (payroll gross excepted) |
| `assert_gold_masked_label_consistent` | label/flag disagree, or unmasked row is not org/government/payroll gross |
| `assert_gold_masked_rows_have_no_identifier` | masked row (or payroll gross row) has payee_id or payee_alias_id |
| `assert_gold_no_hash_columns` | any hash/dedupe/fingerprint column exists in gold |
| `assert_gold_masked_fields_null` | masked row (or payroll gross row) has description or address |
| `assert_gold_masked_keeps_check_and_invoice` | gold check/invoice differs from silver (i.e. blanked) |
| `assert_gold_payroll_gross_shows_name` | gross payroll row masked, blank, or labeled |
| `assert_gold_payroll_non_gross_masked` | non-gross payroll row shows a name or id |
| `assert_payroll_component_present` | payroll row without component, or component on non-payroll row |
| `assert_gold_has_no_restricted_columns`, `assert_gold_masked_name_not_leaked` | raw/employee columns in gold; masked name equals raw |
| `assert_api_role_has_no_silver_access` | ml_api_ro / ml_grp_api_ro has any privilege on silver, or role missing |

## 7. Test cases
| # | Row | Expected gold |
|---|---|---|
| 1 | ACME PLUMBING LLC, vendor_payment | ACME PLUMBING LLC, payee_id set |
| 2 | City of Saint Paul, vendor_payment | CITY OF SAINT PAUL, payee_id set |
| 3 | Smith, John, vendor_payment, has address + description | Private individual; ids/description/address NULL; check + invoice kept |
| 4 | Payroll gross, DOE, JANE | DOE JANE shown; no ids; description NULL |
| 5 | Payroll deduction, DOE, JANE | Private individual; no ids; amount kept |
| 6 | Payroll benefit | Private individual; no ids |
| 7 | Payroll garnishment | Private individual; no ids |
| 8 | Payroll unknown component | Private individual (fail closed) |
| 9 | Journal Entry | Private individual; row kept |
| 10 | alias with no classification row | Private individual (fail closed) |
| 11 | ABC SERVICES INC in MFIP/assistance context | Private individual |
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
- AE's `dbt/models/silver/transaction.sql` currently keeps only `record_type = 'payment'`, which conflicts with completeness.
