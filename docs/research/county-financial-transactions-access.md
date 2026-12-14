# County Financial Transaction Access — Research Brief

**Project:** Municipal Ledger  
**Scope:** All 87 Minnesota counties  
**Target data:** Financial transactions from **2025-01-01** through the **most recent closed reporting period**  
**Goal:** Build a publishable, transaction-level (or best-available) dataset for public consumption  
**Research date:** 2026-06-24  
**Status:** Phase 1 complete — framework + channel taxonomy; per-county matrix requires Phase 2 verification

---

## Executive summary

**There is no statewide API for county-level financial transactions.** Minnesota counties are independent data custodians. Transaction detail must be obtained **county by county** through a mix of:

1. **Self-serve transparency portals** (OpenGov, Ramsey Open Finance, dashboards) — fastest where transaction exports exist
2. **Minnesota Government Data Practices Act (MGDPA) requests** — universal fallback; required for most counties
3. **Board-published warrant/claims PDFs** — partial, meeting-by-meeting; useful supplement, not a full ledger
4. **Office of the State Auditor (OSA) reports** — **aggregate fund-level only**, not transaction detail

**Most expedient overall strategy:** Run a **tiered playbook** — scrape/export from portals where they exist; batch **GovQA portal requests** for metro counties; email/PDF template requests for the long tail; parse PDF warrant lists only when no electronic export is offered.

**API reality:** Hennepin County operates a [developer portal](https://apideveloper.hennepincounty.gov/) (Azure API Management), but it is **not a public financial/checkbook API**. No Minnesota county was found offering a documented, open REST API for AP/check register data. Ramsey’s [Open Finance](https://openfinance.ramseycountymn.gov/) and OpenGov portals are **web UI + CSV export**, not open APIs.

---

## What “financial transactions” means here

For a publishable ledger, target records from the county **general ledger / ERP accounts payable** module:


| Include         | Examples                                                  |
| --------------- | --------------------------------------------------------- |
| Disbursements   | Checks, ACH, wire, EFT                                    |
| Vendor payments | Invoice payments, contract draws                          |
| P-card          | Purchase card transactions (often separate report)        |
| Warrants        | Board-approved claim batches (often precursor to payment) |



| Usually exclude (unless specifically needed) | Notes                                                   |
| -------------------------------------------- | ------------------------------------------------------- |
| Payroll line items                           | Often partially nonpublic (§ 13.43)                     |
| Individual assistance payments               | Privacy restrictions                                    |
| Inter-fund journal entries                   | Needed for reconciliation but not “vendor transactions” |


**“Most recent closed reporting period”** — clarify per county in each request:

- Counties typically close books **monthly**; annual ACFR lags **6–10 months**  
- For transaction requests, ask for data through the **latest month-end closed in the ERP**, not the latest published ACFR  
- OSA **2024 County Finances Report** raw data (Excel) reflects **calendar 2024 fund aggregates** — useful for validation, **not** a substitute for transactions

---

## Legal framework (Minnesota)

All county data is **presumed public** unless classified otherwise ([Minn. Stat. § 13.03](https://www.revisor.mn.gov/statutes/cite/13.03)).

### How to request


| Requirement           | Detail                                                                                                                                                                                    |
| --------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Law                   | **MGDPA / Minn. Stat. Chapter 13** — not federal FOIA                                                                                                                                     |
| Form                  | **Written** request (email, portal submission, or letter)                                                                                                                                 |
| Identity              | **Not required** to provide name or reason                                                                                                                                                |
| Inspection            | **Free**                                                                                                                                                                                  |
| Copies                | Actual cost of search/retrieval/copy; ≤100 pages B&W often capped at **$0.25/page**                                                                                                       |
| Timeline              | **10 business days** to respond or explain delay/cost ([§ 13.03, subd. 3](https://www.revisor.mn.gov/statutes/cite/13.03))                                                                |
| Responsible authority | County board appoints RA for non-elected-office data; elected officials are RA for their own offices ([MN Admin guidance PDF](https://mn.gov/admin/assets/howtorequest_tcm36-309309.pdf)) |


**Direct to:** County Administrator / Auditor / Finance Director **or** county Data Practices Responsible Authority (listed in each county’s data practices policy).

### Request wording matters

Ask for **access to data**, not answers to questions. Example:

> “I request copies of all public accounts payable transaction records from 2025-01-01 through [date], including vendor name, amount, transaction date, fund, department, account code, check/warrant number, and description.”

Template: `[templates/mgdpa-transaction-request.md](templates/mgdpa-transaction-request.md)`

---

## Access channel taxonomy

Use this to classify each county and choose the fastest path.


| Tier  | Channel                                                                            | Transaction detail?           | Typical effort              | Notes                                                                                                     |
| ----- | ---------------------------------------------------------------------------------- | ----------------------------- | --------------------------- | --------------------------------------------------------------------------------------------------------- |
| **A** | OpenGov / Open Finance with **Vendor Payments** or transaction report + CSV export | Often **partial–full**        | Low (self-serve)            | Filter date range → Share → Spreadsheet (.csv). May cap export size (~50k rows); chunk by month if needed |
| **B** | Financial dashboard (Power BI, Tableau, custom)                                    | Usually **aggregated**        | Medium                      | May not satisfy transaction request; still submit MGDPA for detail                                        |
| **C** | GovQA / JustFOIA / similar **Data Practices portal**                               | None until fulfilled          | Medium                      | Submit structured request; track in portal                                                                |
| **D** | Email / PDF data practices policy + form                                           | None until fulfilled          | Medium–high                 | Default for most rural counties                                                                           |
| **E** | Board **warrant lists** in meeting PDFs only                                       | **Partial** (approved claims) | High (scrape + PDF extract) | See [county-financial-pdf-extract skill](../../.cursor/skills/county-financial-pdf-extract/SKILL.md)      |
| **F** | OSA / ACFR / budget summaries only                                                 | **Aggregate**                 | Low                         | Baseline validation, not transaction source                                                               |


---

## Confirmed platform findings (Phase 1)

### GovQA Data Request portals (verified live)

These counties have `{slug}.govqa.us` public records / data practices portals:


| County   | Portal URL                                                                                     |
| -------- | ---------------------------------------------------------------------------------------------- |
| Hennepin | [https://hennepincountymn.govqa.us/WEBAPP/_rs/](https://hennepincountymn.govqa.us/WEBAPP/_rs/) |
| Ramsey   | [https://ramseycounty.govqa.us/WEBAPP/_rs/](https://ramseycounty.govqa.us/WEBAPP/_rs/)         |
| Scott    | [https://scottcountymn.govqa.us/WEBAPP/_rs/](https://scottcountymn.govqa.us/WEBAPP/_rs/)       |
| Stearns  | [https://stearnscountymn.govqa.us/WEBAPP/_rs/](https://stearnscountymn.govqa.us/WEBAPP/_rs/)   |
| Winona   | [https://winonacountymn.govqa.us/WEBAPP/_rs/](https://winonacountymn.govqa.us/WEBAPP/_rs/)     |
| Itasca   | [https://itascacountymn.govqa.us/WEBAPP/_rs/](https://itascacountymn.govqa.us/WEBAPP/_rs/)     |


**Process:** Submit Request → paste MGDPA template → specify electronic CSV export → track in My Records Center. Anonymous submission supported on several portals.

### OpenGov transparency portals (verified live)


| County    | Portal URL                                                                                           | Notes                                                   |
| --------- | ---------------------------------------------------------------------------------------------------- | ------------------------------------------------------- |
| Anoka     | [https://anokacountymn.opengov.com/transparency](https://anokacountymn.opengov.com/transparency)     | Also linked from county site `/691/Transparency-Portal` |
| Steele    | [https://costeelemn.opengov.com/transparency](https://costeelemn.opengov.com/transparency)           | County docs describe as financial transparency tool     |
| St. Louis | [https://stlouiscountymn.opengov.com/transparency](https://stlouiscountymn.opengov.com/transparency) | Budget explorer; verify transaction-level reports       |
| Winona    | [https://winonacountymn.opengov.com/transparency](https://winonacountymn.opengov.com/transparency)   | Also has GovQA for formal requests                      |


**Process:** Open **Vendor Payments** or **Transaction Details** report (if present) → filter dates from 2025-01-01 → **Share → Spreadsheet (.csv)**. If only budget/department rollups appear, escalate to Tier C/D MGDPA request for ERP extract.

### Ramsey Open Finance (distinct from OpenGov)


| Resource         | URL                                                                                                                                                                              |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Open Finance hub | [https://openfinance.ramseycountymn.gov/](https://openfinance.ramseycountymn.gov/)                                                                                               |
| Open Expenditure | (linked from hub — web UI)                                                                                                                                                       |
| Data Practices   | [https://www.ramseycountymn.gov/your-government/open-government/data-practices-requests](https://www.ramseycountymn.gov/your-government/open-government/data-practices-requests) |


Ramsey publishes open expenditure tooling **and** requires/formalizes data practices via GovQA. Try self-serve export first; MGDPA for gaps.

### Hennepin County


| Resource                    | URL                                                                                                                                                                                                          | Use                                                       |
| --------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------- |
| Data Request Portal (GovQA) | [https://hennepincountymn.govqa.us/WEBAPP/_rs/](https://hennepincountymn.govqa.us/WEBAPP/_rs/)                                                                                                               | **Primary** for transaction extract                       |
| Reporting & accountability  | [https://www.hennepincounty.gov/government/about/budget-financial-management/reporting-accountability](https://www.hennepincounty.gov/government/about/budget-financial-management/reporting-accountability) | ACFR PDFs, revenue/expenditure **dashboard** (aggregated) |
| Developer portal            | [https://apideveloper.hennepincounty.gov/](https://apideveloper.hennepincounty.gov/)                                                                                                                         | **Not** financial checkbook API                           |
| Finance contact             | [obf.internet@hennepin.us](mailto:obf.internet@hennepin.us)                                                                                                                                                  | Follow-up on export format                                |


### Dakota County


| Resource             | Notes                                                                                                                            |
| -------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| Budget & Finance     | [https://www.co.dakota.mn.us/Government/BudgetFinance](https://www.co.dakota.mn.us/Government/BudgetFinance) — ACFR, budget docs |
| OpenGov              | Used **internally** for reporting (per budget PDFs); **no public check register found**                                          |
| **Recommended path** | MGDPA to Finance / Auditor requesting ERP export (Oracle GL)                                                                     |


### Washington County


| Resource       | URL                                                                                                        |
| -------------- | ---------------------------------------------------------------------------------------------------------- |
| Data Practices | [https://www.co.washington.mn.us/1822/Data-Practices](https://www.co.washington.mn.us/1822/Data-Practices) |


### St. Louis County


| Resource                | URL                                                                                                                                                                              |
| ----------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Data Practices Requests | [https://www.stlouiscountymn.gov/departments-a-z/administration/data-practices-requests](https://www.stlouiscountymn.gov/departments-a-z/administration/data-practices-requests) |
| OpenGov                 | [https://stlouiscountymn.opengov.com/transparency](https://stlouiscountymn.opengov.com/transparency)                                                                             |


### State-level (not county transactions, useful for validation)


| Resource                     | URL                                                                                                                                                                                        | Granularity             |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------- |
| OSA County Finances raw data | [https://www.osa.state.mn.us/reports-data-analysis/reports/local-government-finances-report/](https://www.osa.state.mn.us/reports-data-analysis/reports/local-government-finances-report/) | Fund-level annual       |
| Transparency MN (state)      | [https://mn.gov/mmb/transparency-mn/](https://mn.gov/mmb/transparency-mn/)                                                                                                                 | **State** payments only |


---

## Recommended expedient process (step-by-step)

### Phase 0 — One-time setup (1–2 days)

1. Define **canonical schema** for published dataset (see template fields in MGDPA letter).
2. Stand up tracking table: `[county_access_matrix.csv](county_access_matrix.csv)`.
3. Pre-fill known GovQA/OpenGov URLs from this doc.
4. Batch-calibrate **date end** language: *“through the latest ERP month-end closed as of [request date]”*.

### Phase 1 — Quick wins: portal exports (Week 1)

**Counties with OpenGov/Open Finance (start here):** Anoka, Steele, St. Louis, Winona, Ramsey (+ any others found in matrix).

For each:

1. Log in to transparency portal (no account usually required).
2. Locate **Vendor Payments / Transactions** report.
3. Export CSV by month from **2025-01-01** to latest available.
4. Load to bronze → normalize → validate row counts and monthly totals.
5. If export is **aggregated only**, open GovQA/MGDPA ticket same day.

### Phase 2 — Batch MGDPA via GovQA (Week 1–2)

Submit parallel requests to all GovQA counties (list above + any discovered in matrix):

- Attach standardized language from template.  
- Request **CSV/Excel from ERP**, not PDF.  
- Ask responsible authority to confirm **closing date** of extracted data.

### Phase 3 — Email/long-tail counties (Week 2–4)

For counties without GovQA:

1. Download county **Data Practices Policy for Members of the Public** (usually PDF on county site or DocumentCenter).
2. Email Responsible Authority / designee with template.
3. Example counties with published policies: Nicollet, Itasca, Pope, Aitkin (homepage signals).

**Email discovery heuristic:** `{auditor|administrator|finance}@co.{county}.mn.us` or contact form on Finance department page.

### Phase 4 — PDF / board warrant fallback

When county responds *“we only publish warrants in board packets”*:

1. Scrape board agenda archive from 2025-01-01.
2. Download **Claims / Warrant List** attachments.
3. Apply [county-financial-pdf-extract](../../.cursor/skills/county-financial-pdf-extract/SKILL.md) skill.
4. Mark coverage gaps (meetings skipped, missing attachments) and re-request electronic records.

### Phase 5 — Publish

- Harmonize to single schema across counties.  
- Document **provenance** (portal export vs MGDPA response vs PDF parse).  
- Publish with **freshness date** and known limitations (e.g., p-card lag, redactions).

---

## Per-county process (decision tree)

```
START: County = X
│
├─ Has OpenGov/Open Finance with transaction-level export?
│   YES → Export CSV 2025-01-01 → latest → DONE (verify completeness)
│   NO  ↓
│
├─ Has GovQA / online Data Practices portal?
│   YES → Submit MGDPA template (request CSV) → track → DONE on receipt
│   NO  ↓
│
├─ Published Data Practices policy with email/RA contact?
│   YES → Email template to RA → follow up at 10 business days
│   NO  ↓
│
├─ Call County Auditor / Finance; ask for RA contact + electronic AP export
│
└─ Fallback: board warrant PDFs + PDF extraction skill (partial coverage)
```

---

## Data practices documentation — what each county should have

Under MGDPA, counties must publish policies for **members of the public**. Expect:


| Document                       | Typical location                                  | What to extract                         |
| ------------------------------ | ------------------------------------------------- | --------------------------------------- |
| Data Practices Policy (public) | County website → Admin / Auditor / Data Practices | RA name, email, fees, response timeline |
| Data Request Form (optional)   | PDF or web form                                   | Preferred submission channel            |
| Responsible Authority list     | HR / Admin / Open Government                      | Correct routing                         |
| GovQA portal                   | Linked from Open Government page                  | Online submission URL                   |


**Homepage scan (automated, 2026-06-24):** 15/87 county homepages mention “data practices”; this **undercounts** counties that bury policies on subpages. Phase 2 should crawl `/DocumentCenter`, `/Government`, and site search for each county.

---

## What OSA data gives you (and does not)

The [2023 Minnesota County Finances Report - Raw Data](https://www.osa.state.mn.us/reports-data-analysis/reports/local-government-finances-report/) (and similar years) provides **one row per county-fund** with revenues/expenditures/debt — **not individual transactions**.

**Use OSA for:** cross-checking annual totals after aggregating your transaction dataset.  
**Do not use OSA for:** transaction-level publication.

---

## Risks and limitations


| Risk                         | Mitigation                                                                                                                 |
| ---------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| Counties refuse or delay     | Cite § 13.03; appeal to County Board / IPAD ([Information Policy Analysis Division](https://mn.gov/admin/data-practices/)) |
| PDF-only responses           | Re-request native electronic format; counties must provide electronic if they maintain it electronically                   |
| Redactions (privacy)         | Expect redaction of account numbers, some employee pay; vendor payments generally public                                   |
| ERP migration / format drift | Document source system in matrix; per-county normalizers                                                                   |
| OpenGov export caps          | Chunk by month/quarter                                                                                                     |
| No API                       | Plan for semi-automated requests, not fully automated 87-county pull                                                       |


---

## Phase 2 work items

- Complete `[county_access_matrix.csv](county_access_matrix.csv)` for all 87 counties  
- Run `pipelines/county_access_survey/` (to be built) — GovQA/OpenGov probe + data practices PDF URL  
- Pilot 3 counties end-to-end: **Ramsey** (Open Finance), **Nicollet** (email PDF policy), **Steele** (OpenGov)  
- Define publishable schema in `models/`  
- Legal review before publishing raw payee data at scale

---

## References

- [How to Request Data from a Minnesota Government Entity (PDF)](https://mn.gov/admin/assets/howtorequest_tcm36-309309.pdf)  
- [Minn. Stat. Chapter 13 — Government Data Practices](https://www.revisor.mn.gov/statutes/cite/13)  
- [OSA Local Government Finances Report](https://www.osa.state.mn.us/reports-data-analysis/reports/local-government-finances-report/)  
- [Ramsey Open Finance](https://openfinance.ramseycountymn.gov/)  
- [OpenGov CSV export guide (example)](https://stories.opengov.com/alamedaca/published/hboS51R23)  
- Project template: `[templates/mgdpa-transaction-request.md](templates/mgdpa-transaction-request.md)`  
- PDF ingestion skill: `[.cursor/skills/county-financial-pdf-extract/SKILL.md](../../.cursor/skills/county-financial-pdf-extract/SKILL.md)`

