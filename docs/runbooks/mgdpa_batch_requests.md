# MGDPA batch requests — all 87 counties

Generate personalized **Minnesota Government Data Practices Act (MGDPA)** transaction
requests for every county, track delivery in a manifest, and send manually from your
mail client.

This pipeline prepares drafts and a tracking spreadsheet. It can also **send via SMTP**
(PrivateEmail / Namecheap) when you pass `--send`.

## Prerequisites

1. County matrix populated (`docs/research/county_access_matrix.csv`)
2. Requester identity configured in `.env`:

```bash
MGDPA_REQUESTER_EMAIL="reply@municipalledger.org"
MGDPA_ANONYMOUS=true
# BCC defaults to MGDPA_SMTP_USERNAME if unset — use primary mailbox, not alias
```

1. PrivateEmail SMTP credentials in `.env`:

```bash
MGDPA_SMTP_HOST=mail.privateemail.com
MGDPA_SMTP_PORT=465
MGDPA_SMTP_USE_SSL=true
# Primary mailbox login — aliases cannot authenticate SMTP on PrivateEmail
MGDPA_SMTP_USERNAME=your-primary-mailbox@yourdomain.org
MGDPA_SMTP_PASSWORD=your-mailbox-password
# Visible From / Reply-To can still be the alias counties should reply to
MGDPA_SMTP_FROM=reply@municipalledger.org
MGDPA_REQUESTER_EMAIL=reply@municipalledger.org
```

## Generate all 87 requests

```bash
cd /home/charles/prj-municipal-ledger
source .venv/bin/activate
set -a && source .env && set +a

python pipelines/mgdpa_requests/run.py
```

Outputs:


| Artifact                      | Location                                      |
| ----------------------------- | --------------------------------------------- |
| Email drafts (one per county) | `data/mgdpa_requests/emails/{county_key}.md` |
| Tracking manifest             | `data/mgdpa_requests/manifest.csv`            |


## Send workflow

### 1. Resolve missing recipient emails

The manifest `recipient_email` column will be blank for many counties. For each blank row:

1. Open `data_practices_url` and find the **Responsible Authority** or designee email
2. If no email, call the county administrator / auditor-treasurer office and ask for the
  data practices contact
3. Update `recipient_email` in the manifest before sending

Counties with **GovQA** portals (`delivery_channel=govqa_or_email`) may accept portal
submissions, but email to the Responsible Authority still satisfies MGDPA. For Hennepin,
Ramsey, Scott, Stearns, Winona, and Itasca, consider submitting via GovQA **and** emailing
the RA if you have an address.

### 2. Send via SMTP (PrivateEmail)

```bash
# Preview what would send (no mail leaves your machine)
python pipelines/mgdpa_requests/run.py --send-only --anonymous

# Send one county as a live test
python pipelines/mgdpa_requests/run.py --send-only --send --anonymous --county-key aitkin

# Regenerate drafts, then send all resolved recipients
python pipelines/mgdpa_requests/run.py --send --anonymous
```

Behavior:

- **Default without `--send`:** dry-run only (logs intended recipients)
- `**--anonymous`:** omits display name; adds anonymous MGDPA language to the body
- **GovQA counties** without a resolved email are skipped automatically (submit those via portal)
- `**MGDPA_BCC_EMAIL`:** optional; defaults to `**MGDPA_SMTP_USERNAME`** (primary mailbox)
- `**data/mgdpa_requests/send_log.csv`:** append-only log of every dry-run, send, and failure
- `**MGDPA_SEND_DELAY`:** pause between messages (default 30s) to reduce spam filtering

### 3. Manual send (alternative)

For each county:

1. Open `data/mgdpa_requests/emails/{county_key}.md`
2. Paste into a new email (BCC yourself for audit trail)
3. Set `To:` from the manifest once resolved
4. Send

### 4. Update manifest status

After sending, update the manifest row:


| Column              | Value                                             |
| ------------------- | ------------------------------------------------- |
| `status`            | `sent`                                            |
| `sent_date`         | ISO date (e.g. `2026-06-24`)                      |
| `response_due_date` | Already set to 10 business days from request date |


When counties respond, move through: `responded` → `fulfilled` or `denied`.

Re-running `python pipelines/mgdpa_requests/run.py` preserves rows already marked
`sent`, `responded`, `fulfilled`, or `denied`.

## Options

```bash
# Single county test
python pipelines/mgdpa_requests/run.py --county-key scott

# Skip live contact scraping (matrix finance_contact only)
python pipelines/mgdpa_requests/run.py --skip-contact-scrape

# Custom output location
python pipelines/mgdpa_requests/run.py --output-dir /tmp/mgdpa_batch

# SMTP send options
python pipelines/mgdpa_requests/run.py --send-only --send --anonymous
python pipelines/mgdpa_requests/run.py --send --anonymous --include-govqa-without-email
```

## Why email all 87?

OpenGov and other transparency portals expose **budget aggregates**, not AP transaction
detail, for most Minnesota counties. MGDPA is the universal channel that compels counties
to provide public ERP exports (CSV/Excel) when the underlying records are not classified
nonpublic.

## Response handling


| Response                   | Action                                                       |
| -------------------------- | ------------------------------------------------------------ |
| CSV/Excel delivered        | Load into bronze ingestion pipeline; mark `fulfilled`        |
| Fee estimate               | Decide whether to approve; reply in writing                  |
| Partial data / PDF only    | Follow up citing preferred format in original request        |
| Denial with statutory cite | Log basis; evaluate appeal to Commissioner of Administration |
| No response by due date    | Send written follow-up citing § 13.03, subd. 3               |


## Legal note

This is operational guidance, not legal advice. MGDPA (Minn. Stat. Chapter 13) applies —
not federal FOIA. Identity and purpose are **not** required to submit a request.