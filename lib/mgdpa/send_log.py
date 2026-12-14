from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

SEND_LOG_COLUMNS = [
    "logged_at",
    "county_key",
    "county_name",
    "to_email",
    "bcc_email",
    "from_email",
    "reply_to",
    "subject",
    "status",
    "error",
]


class SendLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            with self.path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=SEND_LOG_COLUMNS)
                writer.writeheader()

    def append(
        self,
        *,
        county_key: str,
        county_name: str,
        to_email: str,
        bcc_email: str | None,
        from_email: str,
        reply_to: str,
        subject: str,
        status: str,
        error: str = "",
    ) -> None:
        row = {
            "logged_at": datetime.now(timezone.utc).isoformat(),
            "county_key": county_key,
            "county_name": county_name,
            "to_email": to_email,
            "bcc_email": bcc_email or "",
            "from_email": from_email,
            "reply_to": reply_to,
            "subject": subject,
            "status": status,
            "error": error,
        }
        with self.path.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=SEND_LOG_COLUMNS)
            writer.writerow(row)
