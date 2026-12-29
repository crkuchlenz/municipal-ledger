"""Second-layer masking rules shared by the API (app/main.py) and the Parquet exporter (export_parquet.py).

Gold (dbt/models/gold/transaction_public.sql, gold contract v1) does the masking. This module re-checks it
as defense in depth, so a row that gold wrongly left unmasked is still masked before it leaves the API or
the export. Masking hides payee identity fields only; it never drops rows.

Rules (gold contract v1, api/gold_contract_v1.json):
  * A row is masked when gold's is_masked is true or NULL, or payee_name is NULL or 'Private individual'.
  * Non-payroll rows are also masked unless payee_type is 'organization', 'government' or 'aggregate'
    (fail closed: 'individual', 'unknown', NULL and any unrecognized type are masked).
  * Payroll rows follow gold's is_masked. Second payroll check: a payroll row whose payroll_component is
    not 'gross' (NULL, 'deduction', 'benefit', 'garnishment', 'employer_contribution', 'net', 'other',
    'unknown' or anything else) is masked unless payee_type = 'aggregate'.
  * Masked rows: payee_name 'Private individual'; description, payee_address, payee_id and
    payee_alias_id NULL. check_number and invoice_number are kept.
  * description is also NULL when is_sensitive_context is true.
"""

from __future__ import annotations

from typing import Any

MASKED_PAYEE_NAME = "Private individual"
PAYROLL = "payroll"
AGGREGATE_PAYEE_TYPE = "aggregate"
GROSS = "gross"
# Non-payroll payee types that may be shown. Everything else fails closed.
PUBLIC_PAYEE_TYPES = frozenset({"organization", "government", "aggregate"})
# Documented payroll components (gold contract v1). Only 'gross' can show a named employee.
PAYROLL_COMPONENTS = (
    "gross",
    "deduction",
    "benefit",
    "garnishment",
    "employer_contribution",
    "net",
    "other",
    "unknown",
)
# Identity fields nulled on masked rows (payee_alias_id is never exported, but is nulled if present).
MASKED_NULL_FIELDS = ("description", "payee_address", "payee_id", "payee_alias_id")


def _lower(value: Any) -> str:
    return "" if value is None else str(value).strip().lower()


def masked_sql(cols: set[str]) -> str:
    """SQL boolean expression: true when the second layer masks the row.

    Uses the %(masked_name)s parameter. Columns that gold lacks are treated as missing values,
    which fail closed.
    """
    parts = ["payee_name IS NULL", "payee_name = %(masked_name)s"]
    parts.append("COALESCE(is_masked, true)" if "is_masked" in cols else "true")
    has_type = "transaction_type" in cols
    is_payroll = "COALESCE(lower(transaction_type), '') = 'payroll'" if has_type else "false"
    if "payee_type" in cols:
        not_public = "COALESCE(lower(payee_type), 'unknown') NOT IN ('organization', 'government', 'aggregate')"
    else:
        not_public = "true"
    parts.append(f"(NOT ({is_payroll}) AND {not_public})" if has_type else f"({not_public})")
    if has_type:
        comp = "payroll_component" if "payroll_component" in cols else "NULL"
        non_gross = f"COALESCE(lower({comp}), '') <> 'gross'"
        not_aggregate = "COALESCE(lower(payee_type), '') <> 'aggregate'" if "payee_type" in cols else "true"
        parts.append(f"({is_payroll} AND {non_gross} AND {not_aggregate})")
    return "(" + " OR ".join(parts) + ")"


def is_masked_row(row: dict[str, Any]) -> bool:
    """Python equivalent of masked_sql, for row-by-row checks (Parquet exporter, tests)."""
    if row.get("is_masked") is not False:
        return True
    name = row.get("payee_name")
    if name is None or name == MASKED_PAYEE_NAME:
        return True
    payee_type = _lower(row.get("payee_type"))
    if _lower(row.get("transaction_type")) == PAYROLL:
        return _lower(row.get("payroll_component")) != GROSS and payee_type != AGGREGATE_PAYEE_TYPE
    return (payee_type or "unknown") not in PUBLIC_PAYEE_TYPES


def mask_row(row: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a gold row with the second-layer masking applied."""
    out = dict(row)
    masked = is_masked_row(row)
    if "is_masked" in out or masked:
        out["is_masked"] = masked
    if masked:
        out["payee_name"] = MASKED_PAYEE_NAME
        for field in MASKED_NULL_FIELDS:
            if field in out:
                out[field] = None
    if out.get("is_sensitive_context") is True:
        out["description"] = None
    return out


def masking_violations(row: dict[str, Any]) -> list[str]:
    """Privacy problems in an already-published row (API response or Parquet row). Empty list = OK."""
    problems: list[str] = []
    if is_masked_row(row):
        if row.get("payee_name") != MASKED_PAYEE_NAME:
            problems.append("masked row shows a payee name")
        if row.get("is_masked") is not True:
            problems.append("masked row not flagged is_masked")
        for field in MASKED_NULL_FIELDS:
            if row.get(field) is not None:
                problems.append(f"masked row has {field}")
    if row.get("is_sensitive_context") is True and row.get("description") is not None:
        problems.append("sensitive-context row has description")
    if row.get("payee_alias_id") is not None:
        problems.append("payee_alias_id present")
    return problems
