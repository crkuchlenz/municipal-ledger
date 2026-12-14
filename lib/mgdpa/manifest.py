from __future__ import annotations

import csv
from pathlib import Path

MANIFEST_COLUMNS = [
    "county_key",
    "name",
    "website_url",
    "delivery_channel",
    "recipient_email",
    "recipient_source",
    "govqa_url",
    "data_practices_url",
    "request_subject",
    "request_file",
    "status",
    "sent_date",
    "response_due_date",
    "notes",
]


def load_manifest(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}

    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return {row["county_key"]: row for row in reader if row.get("county_key")}


def save_manifest(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in MANIFEST_COLUMNS})
