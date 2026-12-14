from __future__ import annotations

import logging
import time
from datetime import date
from pathlib import Path

from lib.mgdpa.send_log import SendLog
from lib.mgdpa.smtp import SmtpConfig, build_message, send_message

logger = logging.getLogger(__name__)


def send_manifest_rows(
    rows: list[dict[str, str]],
    *,
    config: SmtpConfig,
    anonymous: bool = False,
    send_delay_seconds: float = 30.0,
    skip_govqa_without_email: bool = True,
    dry_run: bool = True,
    send_log_path: Path | None = None,
) -> tuple[list[dict[str, str]], dict[str, int]]:
    stats = {
        "sent": 0,
        "skipped_no_recipient": 0,
        "skipped_govqa": 0,
        "skipped_already_sent": 0,
        "failed": 0,
        "dry_run": 0,
    }
    today = date.today().isoformat()
    send_log = SendLog(send_log_path) if send_log_path else None

    for row in rows:
        status = row.get("status", "")
        if status in {"sent", "responded", "fulfilled", "denied"}:
            stats["skipped_already_sent"] += 1
            continue

        recipient = (row.get("recipient_email") or "").strip()
        if not recipient:
            if skip_govqa_without_email and row.get("govqa_url"):
                stats["skipped_govqa"] += 1
                row["notes"] = (
                    (row.get("notes") or "")
                    + " Skipped email send: use GovQA portal; no recipient email resolved."
                ).strip()
            else:
                stats["skipped_no_recipient"] += 1
                row["notes"] = (
                    (row.get("notes") or "") + " Skipped email send: recipient email missing."
                ).strip()
            continue

        subject = row.get("request_subject", "")
        request_file = row.get("request_file", "")
        if not subject or not request_file:
            stats["failed"] += 1
            row["notes"] = ((row.get("notes") or "") + " Skipped email send: draft missing.").strip()
            continue

        body = _load_body_from_draft(request_file)
        message = build_message(
            to_email=recipient,
            subject=subject,
            body=body,
            config=config,
            anonymous=anonymous,
        )

        if dry_run:
            stats["dry_run"] += 1
            logger.info(
                "DRY RUN would send to %s (%s), BCC %s: %s",
                recipient,
                row.get("county_key"),
                config.bcc_email or "(none)",
                subject,
            )
            if send_log:
                send_log.append(
                    county_key=row.get("county_key", ""),
                    county_name=row.get("name", ""),
                    to_email=recipient,
                    bcc_email=config.bcc_email,
                    from_email=config.from_email,
                    reply_to=config.reply_to,
                    subject=subject,
                    status="dry_run",
                )
            continue

        try:
            send_message(message, config)
            row["status"] = "sent"
            row["sent_date"] = today
            stats["sent"] += 1
            logger.info(
                "Sent to %s (%s), BCC %s",
                recipient,
                row.get("county_key"),
                config.bcc_email or "(none)",
            )
            if send_log:
                send_log.append(
                    county_key=row.get("county_key", ""),
                    county_name=row.get("name", ""),
                    to_email=recipient,
                    bcc_email=config.bcc_email,
                    from_email=config.from_email,
                    reply_to=config.reply_to,
                    subject=subject,
                    status="sent",
                )
        except Exception as exc:
            stats["failed"] += 1
            row["notes"] = ((row.get("notes") or "") + f" Send failed: {exc}").strip()
            logger.error("Failed to send %s: %s", row.get("county_key"), exc)
            if send_log:
                send_log.append(
                    county_key=row.get("county_key", ""),
                    county_name=row.get("name", ""),
                    to_email=recipient,
                    bcc_email=config.bcc_email,
                    from_email=config.from_email,
                    reply_to=config.reply_to,
                    subject=subject,
                    status="failed",
                    error=str(exc),
                )

        if send_delay_seconds > 0:
            time.sleep(send_delay_seconds)

    return rows, stats


def _load_body_from_draft(request_file: str) -> str:
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    path = Path(request_file)
    if not path.is_absolute():
        path = root / path

    lines = path.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if not line.strip() and index > 0:
            return "\n".join(lines[index + 1 :]).strip()
    return path.read_text(encoding="utf-8").strip()
