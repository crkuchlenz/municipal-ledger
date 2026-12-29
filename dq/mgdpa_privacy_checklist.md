# MGDPA privacy review checklist: before publishing a new source or column (DRAFT, rev. Dec 28 2026 for RC-04)

Decisions below were relayed through ML Data (the lakehouse lead) on Dec 13, 2026. **Completeness first:** every transaction, payroll and journal entries included, is published; privacy is handled by masking identity fields, never by dropping rows.

Owner: ML Data Quality & Governance. Short checklist; fill one copy per source/county.
> **Legal interpretations need verification by a qualified attorney.** This checklist is an engineering screen, not legal advice. Statute text below was checked on the Minnesota Revisor site (revisor.mn.gov) on Dec 13, 2026; classifications can change and exceptions apply.

## A. Source
- [ ] Record government unit, source URL/file, retrieval date, sha256 (provenance).
  - Current gap: `silver.source_document.sha256` is always NULL, and there is no `retrieved_at`; the load time is
    `last_ingested_at`. Ingestion would need to capture per-extract hashes (RC-02).
- [ ] Note how it was obtained (public portal/CSV/PDF download vs MGDPA response). MGDPA responses may include redactions or a mix of data; check the response letter for withheld data.
- [ ] Ask: does the source itself mark any fields as redacted or withheld?

## B. Column-by-column classification
For each column, assign one class and a reason:
- [ ] **Public** (public data on individuals / public data not on individuals; Minn. Stat. 13.02 subd. 14-15; data is public unless classified otherwise, 13.03 subd. 1)
- [ ] **Private** data on individuals (13.02 subd. 12)
- [ ] **Nonpublic** / **protected nonpublic** data not on individuals (13.02 subd. 9, 13)
- [ ] **Confidential** (13.02 subd. 3)
- [ ] Anything not public = "not public data" (13.02 subd. 8a): **do not publish**; keep in restricted layers only.

## C. Sensitive content to look for
- [ ] **Payee is a private individual** (refunds, jury pay, benefits, reimbursements): mask by default (payee_privacy_rule.md).
- [ ] **Welfare data**: data on individuals held by the welfare system are private (13.46 subd. 2). Watch benefit, assistance, foster care, child support, client payments.
- [ ] **Medical data**: generally private (13.384 subd. 3). Watch clinic, hospital, medical vendor descriptions tied to a person.
- [ ] **Employee/personnel data (Minn. Stat. 13.43)**: see section C1. Home addresses, personal phone/email and dates of birth of employees are listed as private in 13.43 subd. 6(e).
- [ ] **Minors / students**: educational data on students (13.32); juvenile records. Treat any minor-related payee or description as do-not-publish pending attorney review.
- [ ] **Social Security numbers**: private (13.355 subd. 1). Also flag TINs that may be SSNs for sole proprietors.
- [ ] **Bank/checking account numbers**: "security information" (13.37 subd. 1(a)), nonpublic/private (13.37 subd. 2). Also routing numbers.
- [ ] **Addresses, phone, email** of individuals: check whether a specific section classifies them; default to not publishing for individuals.
- [ ] **Free-text description / memo** fields: scan for names, addresses, case numbers, medical or benefit terms.
- [ ] **Law enforcement** data (13.82) if a sheriff/police source includes victim or informant details.

## C1. Personnel / payroll data: Minn. Stat. 13.43 (verified on revisor.mn.gov, Dec 13 2026)
> **Attorney review required.** Specifically: (a) showing employee names on payroll gross-pay rows, and (b) treating garnishment lines as private, both need verification by a qualified attorney.

Quoted text:
- 13.43 subd. 2(a): "Except for employees described in subdivision 5 and subject to the limitations described in subdivision 5a, the following personnel data on current and former employees, volunteers, and independent contractors of a government entity is public: (1) name; employee identification number, which must not be the employee's Social Security number; actual gross salary; salary range; terms and conditions of employment relationship; contract fees; actual gross pension; the value and nature of employer paid fringe benefits; and the basis for and the amount of any added remuneration, including expense reimbursement, in addition to salary;"
- 13.43 subd. 4: "All other personnel data is private data on individuals but may be released pursuant to a court order. Data pertaining to an employee's dependents are private data on individuals."
- 13.43 subd. 5: personnel data on undercover law enforcement officers are private.

Notes for the reviewer:
- The statute lists "actual gross salary" and employee name as public, with exceptions (undercover officers, subd. 5a limits). It does **not** name deductions or garnishments; they fall to "all other personnel data" (private) only if they are personnel data. That reading needs attorney confirmation.
- Subd. 2(a)(1) also lists "the value and nature of employer paid fringe benefits" as public. Charles's decision masks benefit lines' identity; whether benefit amounts/types could be public is for attorney review. Amounts are kept either way.
- Employee identification numbers (not SSNs) are listed as public. Lead alignment Dec 14 2026: named gross rows publish the surrogate `payee_id`; masked rows still publish no id. Confirm the surrogate cannot be tied to an SSN.

### C2. Linkage risk: check_number on masked payroll lines
- Masked deduction, benefit, garnishment and employer-contribution rows keep `check_number` (Charles decision, Dec 13 2026).
- RC-04: the C2 linkage test `assert_gold_payroll_check_number_linkage` stays a hard failure on any violation (lead, relayed Dec 28 2026).
  Whether to null `check_number` on masked payroll rows is OPEN until Charles decides; current behaviour keeps it.
- If a **named** gross row shares a `check_number` with those masked rows, a reader can attach the employee's private deductions to their name. The same applies to linking by document + date + amount patterns.
- Read-only check of AE's full Ramsey build (Dec 14 2026): **no exposure today**. All 636,587 payroll rows, including all 167,642 gross rows, have payee 'Payroll', and 0 gross rows are named.
- But the check numbers do overlap: masked non-gross payroll rows sharing a check_number with a gross row: deduction 29,782 of 54,480; benefit 26 of 56,119; employer_contribution 241,523 of 299,112; unknown 13,994 of 59,234. Each payroll check_number falls on a single date (avg 5 rows, max 49), so it behaves like a per-paycheck or per-run reference.
- Therefore, if a future source names employees on gross rows, this linkage becomes real. Test `assert_gold_payroll_check_number_linkage` fails in that case. Mitigation to decide then: null or replace check_number on masked payroll rows, or confirm the number is a batch id shared by many employees. Attorney review if names are published alongside.
- [ ] Linkage test passes before any source with named gross payroll is published.

Policy applied (Charles, relayed by ML Data, Dec 13 2026):
- [ ] Payroll rows are published (completeness), with `payroll_component`.
- [ ] `gross` rows show the employee name and keep `payee_id` (lead alignment, Dec 14 2026; subd. 2(a)(1) lists employee identification number as public, never the SSN). Address and description NULL.
- [ ] deduction / benefit / garnishment / other / unknown rows keep amounts, identity masked.
- [ ] Earlier instruction (payroll masked by default, no employee names) is **superseded** by this decision.

## D. Published layer and API
- [ ] gold/API exposes only columns classified public and reviewed.
- [ ] Masking tests pass (gold privacy tests in `dbt/tests/dq/`, run against `gold.transaction_public`).
- [ ] Completeness tests pass: every silver row is in gold exactly once (`assert_gold_every_silver_row_present`,
  `reconcile_ramsey_bronze_silver_gold`). Ramsey rejects no rows; the old `silver.transaction_reject` checks are retired.
- [ ] Masked rows keep check_number and invoice_number; description, address and ids are NULL.
- [ ] ml_api_ro has no read access to bronze/silver (`dbt/tests/dq/assert_api_role_has_no_silver_access`, `dq/grants_check.sql`).
- [ ] Small counts: could combining public fields re-identify a masked individual (e.g. a unique amount + date + department)? Flag for review.
- [ ] Provenance fields (source URL, retrieval date) contain no personal data.

## E. Sign-off
- [ ] Reviewer, date, source, decision per column recorded.
- [ ] Open legal questions listed for attorney verification.
- [ ] Charles approves before anything is published or exposed publicly.

## F. RC-04 status (Dec 28, 2026, box-only staging)
Published layer: `gold.transaction_public` is the only public table. `gold.payment_public` is retired.
Named gross payroll rows: `payee_alias_id` is NULL (lead confirmation relayed Dec 28, 2026).

Open decisions, held at current behaviour until Charles decides. Legal readings need verification by a qualified attorney.
| # | Question | Current behaviour |
|---|---|---|
| 1 | Law-enforcement payroll names (Minn. Stat. 13.43 subd. 5) | No special handling |
| 2 | Employer-paid benefit rows (Minn. Stat. 13.43 subd. 2(a)) | `employer_contribution` stays masked |
| 3 | Null `check_number` on masked payroll rows once a source names employees | Masked payroll rows keep `check_number` |

RC-03 alignment: `pgcrypto` is deferred until the payee-hash decision lands. Without a salt, `silver.payee.payee_hash` is NULL.

Still flagged for attorney review: showing employee names on gross rows; treating deduction and garnishment lines as private;
whether employer-paid benefit amounts could be public; whether the surrogate `payee_id` can be tied to an SSN; re-identification
through combinations of public fields.
