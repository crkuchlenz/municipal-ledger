from __future__ import annotations

from unittest.mock import MagicMock, patch

from lib.mgdpa.send import send_manifest_rows
from lib.mgdpa.smtp import SmtpConfig, build_message
from lib.mgdpa.template import RequestContext, render_email

SAMPLE_TEMPLATE = """\
# Minnesota Government Data Practices Act — County Financial Transaction Request

**To:** [County Responsible Authority / designee — see county data practices policy]
**From:** [Your name or organization]
**Date:** [YYYY-MM-DD]
**Re:** Request for public financial transaction data under Minn. Stat. Chapter 13

I am writing to the responsible authority for **[County Name]**. This is a formal request for access to government data under the **Minnesota Government Data Practices Act (MGDPA)**, Minnesota Statutes, Chapter 13 — not the federal FOIA.

**Contact (optional under MGDPA, but provided for follow-up):**
[Name] · [Email] · [Phone]
"""


def test_render_email_replaces_placeholders() -> None:
    subject, body = render_email(
        SAMPLE_TEMPLATE,
        RequestContext(
            county_name="Scott County",
            requester_name="Municipal Ledger Project",
            requester_email="ledger@example.org",
            requester_phone="555-0100",
            request_date="2026-06-24",
        ),
    )
    assert subject == "MGDPA request — Scott County financial transaction data"
    assert "Scott County" in body
    assert "[County Name]" not in body
    assert "ledger@example.org" in body
    assert "555-0100" in body
    assert "2026-06-24" in body


def test_render_email_adds_anonymous_note() -> None:
    _, body = render_email(
        SAMPLE_TEMPLATE,
        RequestContext(
            county_name="Anoka County",
            requester_name="Anonymous requester",
            requester_email="reply@municipalledger.org",
            request_date="2026-06-24",
            anonymous=True,
        ),
    )
    assert "submitting this request anonymously" in body


def test_build_message_anonymous_omits_display_name() -> None:
    config = SmtpConfig(
        host="mail.privateemail.com",
        port=465,
        username="reply@municipalledger.org",
        password="secret",
        from_email="reply@municipalledger.org",
        from_name="",
        reply_to="reply@municipalledger.org",
        use_ssl=True,
    )
    message = build_message(
        to_email="auditor@co.example.mn.us",
        subject="Test",
        body="Body",
        config=config,
        anonymous=True,
    )
    assert message["From"] == "reply@municipalledger.org"
    assert message["Reply-To"] == "reply@municipalledger.org"


@patch("lib.mgdpa.send.send_message")
def test_send_manifest_rows_dry_run(mock_send: MagicMock, tmp_path) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text("To: x@example.org\nSubject: Test\n\nHello\n", encoding="utf-8")

    rows = [
        {
            "county_key": "aitkin",
            "name": "Aitkin County",
            "status": "draft",
            "recipient_email": "auditor@co.aitkin.mn.us",
            "request_subject": "MGDPA request — Aitkin County financial transaction data",
            "request_file": str(draft),
            "govqa_url": "",
            "notes": "",
        }
    ]
    config = SmtpConfig(
        host="mail.privateemail.com",
        port=465,
        username="owner@example.org",
        password="secret",
        from_email="reply@municipalledger.org",
        from_name="",
        reply_to="reply@municipalledger.org",
        use_ssl=True,
        bcc_email="owner@example.org",
    )
    log_path = tmp_path / "send_log.csv"

    updated, stats = send_manifest_rows(
        rows,
        config=config,
        dry_run=True,
        send_log_path=log_path,
    )
    assert stats["dry_run"] == 1
    assert updated[0]["status"] == "draft"
    mock_send.assert_not_called()
    assert "dry_run" in log_path.read_text(encoding="utf-8")


def test_smtp_config_defaults_bcc_to_username(monkeypatch) -> None:
    monkeypatch.setenv("MGDPA_SMTP_USERNAME", "owner@example.org")
    monkeypatch.setenv("MGDPA_SMTP_PASSWORD", "secret")
    monkeypatch.delenv("MGDPA_BCC_EMAIL", raising=False)
    config = SmtpConfig.from_env()
    assert config.bcc_email == "owner@example.org"


@patch("lib.mgdpa.send.send_message")
def test_send_manifest_rows_skips_govqa_without_email(mock_send: MagicMock) -> None:
    rows = [
        {
            "county_key": "anoka",
            "name": "Anoka County",
            "status": "draft",
            "recipient_email": "",
            "request_subject": "Subject",
            "request_file": "missing.txt",
            "govqa_url": "https://anokacountymn.govqa.us/WEBAPP/_rs/",
            "notes": "",
        }
    ]
    config = SmtpConfig(
        host="mail.privateemail.com",
        port=465,
        username="owner@example.org",
        password="secret",
        from_email="reply@municipalledger.org",
        from_name="",
        reply_to="reply@municipalledger.org",
        use_ssl=True,
        bcc_email="owner@example.org",
    )

    _, stats = send_manifest_rows(rows, config=config, dry_run=False)
    assert stats["skipped_govqa"] == 1
    mock_send.assert_not_called()
