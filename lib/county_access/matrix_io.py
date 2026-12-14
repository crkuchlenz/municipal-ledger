from __future__ import annotations

import csv
from pathlib import Path

MATRIX_COLUMNS = [
    "county_key",
    "name",
    "website_url",
    "access_tier",
    "opengov_url",
    "open_finance_url",
    "govqa_url",
    "data_practices_url",
    "finance_contact",
    "transaction_export_known",
    "mgdpa_required",
    "notes",
    "research_status",
]


def load_matrix(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}

    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return {row["county_key"]: row for row in reader if row.get("county_key")}


def save_matrix(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MATRIX_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in MATRIX_COLUMNS})


def merge_survey_row(
    existing: dict[str, str] | None,
    surveyed: dict[str, str],
    *,
    preserve_manual: bool,
) -> dict[str, str]:
    if existing is None:
        return surveyed

    merged = dict(existing)
    auto_fields = [
        "access_tier",
        "opengov_url",
        "open_finance_url",
        "govqa_url",
        "data_practices_url",
        "finance_contact",
        "transaction_export_known",
        "mgdpa_required",
        "research_status",
    ]

    for field in auto_fields:
        new_value = surveyed.get(field, "")
        if new_value:
            merged[field] = new_value

    if preserve_manual and existing.get("notes") and existing.get("research_status") == "verified_manual":
        pass
    else:
        merged["notes"] = surveyed.get("notes", merged.get("notes", ""))

    merged["website_url"] = surveyed.get("website_url") or merged.get("website_url", "")
    merged["name"] = surveyed.get("name") or merged.get("name", "")
    return merged
