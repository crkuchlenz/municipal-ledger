# MGDPA privacy review checklist: before publishing a new source or column (DRAFT, rev. Dec 13 2026)

Decisions below were relayed through ML Data (the lakehouse lead) on Dec 13, 2026. **Completeness first:** every transaction, payroll and journal entries included, is published; privacy is handled by masking identity fields, never by dropping rows.

Owner: ML Data Quality & Governance. Short checklist; fill one copy per source/county.
> **Legal interpretations need verification by a qualified attorney.** This checklist is an engineering screen, not legal advice. Statute text below was checked on the Minnesota Revisor site (revisor.mn.gov) on Dec 13, 2026; classifications can change and exceptions apply.

## A. Source
- [ ] Record government unit, source URL/file, retrieval date, sha256 (provenance).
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
- Employee identification numbers (not SSNs) are listed as public, but gold publishes **no** ids for payroll rows (lead decision: no identifiers on masked rows).

Policy applied (Charles, relayed by ML Data, Dec 13 2026):
- [ ] Payroll rows are published (completeness), with `pay_component`.
- [ ] `gross` rows show the employee name, no ids.
- [ ] deduction / benefit / garnishment / other / unknown rows keep amounts, identity masked.
- [ ] Earlier instruction (payroll masked by default, no employee names) is **superseded** by this decision.

## D. Published layer and API
- [ ] gold/API exposes only columns classified public and reviewed.
- [ ] Masking tests pass (gold privacy tests in tests/).
- [ ] Completeness tests pass: every silver row is in gold; no privacy-related rejects.
- [ ] Masked rows keep check_number and invoice_number; description, address and ids are NULL.
- [ ] ml_api_ro has no read access to bronze/silver.
- [ ] Small counts: could combining public fields re-identify a masked individual (e.g. a unique amount + date + department)? Flag for review.
- [ ] Provenance fields (source URL, retrieval date) contain no personal data.

## E. Sign-off
- [ ] Reviewer, date, source, decision per column recorded.
- [ ] Open legal questions listed for attorney verification.
- [ ] Charles approves before anything is published or exposed publicly.
