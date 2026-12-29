---
name: county-financial-pdf-extract
description: Extract structured transaction or warrant data from Minnesota county financial PDFs (board warrant lists, check registers, ACFR supplements). Use when ingesting county PDF responses, board packet attachments, or published warrant schedules for the municipal ledger project.
---

# County Financial PDF Extraction

Use this skill when a county provides financial data as PDF rather than CSV/Excel, or when warrant lists appear in board meeting packets.

## When to apply

- Data Practices response delivered as PDF
- County publishes **warrant list** / **claims docket** in board agenda packets
- ACFR or audit report contains transaction schedules (less common; usually aggregate)

## Document types and extraction strategy

| PDF type | Typical contents | Approach |
|----------|------------------|----------|
| **Warrant / claims list** | Payee, amount, fund, claim number by board meeting date | Table extraction; one row per claim |
| **Check register export (PDF)** | Check #, date, vendor, amount, memo | Table extraction; validate running totals if present |
| **Board packet scan** | Mixed; warrants often in Finance/Auditor section | Locate "Warrant Register" or "Claims" heading first |
| **ACFR** | Fund-level aggregates only | **Not transaction-level** — do not treat as transaction source unless note contains schedule |

## Workflow

1. **Classify the PDF** — warrant list vs check register vs aggregate report.
2. **Save source artifact** — `data/bronze/{county_key}/pdf/{received_at}_{filename}.pdf`
3. **Try text-based extraction first** — if PDF has embedded text, use `pdfplumber` or `tabula-py` for tables.
4. **OCR only if scanned** — use `ocrmypdf` + table extraction; flag lower confidence rows.
5. **Normalize to project schema:**

```
county_key, source_document_id, transaction_date, amount, payee_name,
description, fund_code, fund_name, department, account_code,
check_number, payment_method, source_url, extracted_at
```

6. **Validate:**
   - Amounts parse as numeric; no empty payee on positive amounts
   - Dates fall within requested range (2025-01-01 onward)
   - Row count vs PDF page footer totals if stated
   - Dedupe on `(county_key, check_number, transaction_date, amount, payee_name)`

## Python pattern (pdfplumber)

```python
import pdfplumber
import re
from decimal import Decimal


def extract_warrant_tables(pdf_path: str) -> list[dict]:
    rows = []
    amount_re = re.compile(r"^\$?[\d,]+\.\d{2}$")
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables() or []:
                for cells in table:
                    if not cells or len(cells) < 3:
                        continue
                    # Heuristic: find amount column, payee column — adjust per county layout
                    cleaned = [c.strip() if c else "" for c in cells]
                    amounts = [c for c in cleaned if amount_re.match(c.replace(",", ""))]
                    if not amounts:
                        continue
                    rows.append({"raw_cells": cleaned, "amount": amounts[-1]})
    return rows
```

Adjust column mapping per county after inspecting first PDF from that county; store mapping in `docs/research/county_pdf_layouts/{county_key}.yaml`.

## Red flags

- PDF is image-only scan → OCR required; mark `extraction_method=ocr`
- Vendor names split across lines → merge before normalize
- Summary page only (totals by department) → **not transaction-level**; escalate to new Data Practices request for ERP export
- Purchase card data may be redacted for card numbers (expected); amounts and merchants should remain

## Output

Write normalized rows to staging table or parquet at:
`data/silver/{county_key}/transactions/{load_id}.parquet`

Include metadata sidecar JSON: source file hash, extraction method, row count, date range covered.

## Do not

- Publish private data (SSN, bank account numbers, employee home addresses) — drop or redact per Minn. Stat. § 13.43
- Assume all PDF financial docs are transaction-level (ACFRs usually are not)
- Commit raw PDFs with PII to public repos
