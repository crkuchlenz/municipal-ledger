"""Municipal Ledger read-only transactions API (PoC stub).

GET /v1/transactions over gold.transaction_public (or its deprecated alias gold.payment_public), keyset pagination, private-individual payees masked.
Column contract: ML Analytics Engineering's dbt model dbt/models/gold/transaction_public.sql.
Connects as the ml_api_ro role using the DSN in ML_API_DSN. Run bound to localhost only:
    uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Any

import psycopg
import yaml
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

MASKED_PAYEE_NAME = "Private individual"
DEFAULT_LIMIT = 100
MAX_LIMIT = 1000
CURSOR_VERSION = 2  # v2: transaction_id is text (md5 surrogate key)
SPEC_PATH = Path(__file__).resolve().parent.parent / "openapi.yaml"

# Columns of gold.payment_public per dbt/models/gold/payment_public.sql (the contract).
GOLD_COLUMNS = [
    "transaction_id", "government_unit_id", "government_unit_name", "government_unit_type",
    "transaction_date", "fiscal_year", "payee_name", "payee_type", "payee_id", "amount", "currency",
    "fund_code", "fund_name", "department_code", "department_name", "account_code", "account_name",
    "ucoa_code", "check_number", "payment_method", "description", "source_channel",
    "source_document_id", "source_url", "dq_flags",
]
GOLD_COLUMNS += ["is_masked", "invoice_number", "payee_address"]
# payee_is_masked is a temporary deprecated alias: deliberately NOT read.
# payee_alias_id exists in gold but is never selected or returned (no payee linkage keys).

# ---------------------------------------------------------------- gold names
# Constants so a rename in dbt is a one-line change.
GOLD_SCHEMA = "gold"
# dbt renamed gold to transaction_public (Dec 13 2026, 21:58 CT); payment_public is now a
# DEPRECATED view over it. Prefer the new name, fall back to the alias if only that exists.
GOLD_TABLES = ("transaction_public", "payment_public")
GOLD_TABLE = GOLD_TABLES[0]            # resolved at startup by resolve_relation()
GOLD_RELATION = f"{GOLD_SCHEMA}.{GOLD_TABLE}"
# transaction_type: in dbt/models/gold/transaction_public.sql since Dec 13 2026, 21:58 CT.
# Still tolerated as missing (then every row reports 'payment').
TRANSACTION_TYPE_COLUMN = "transaction_type"
TRANSACTION_TYPES = ("payment", "payroll", "journal_entry", "transfer", "refund", "other")
# While the column is missing, gold holds payments only (silver.transaction is payments only).
DEFAULT_TRANSACTION_TYPE = "payment"
PAYROLL = "payroll"

# ---------------------------------------------------------------- masking policy
# LIVE policy, documented in dbt/models/gold/transaction_public.sql (Dec 13 2026, 21:58 CT):
#   (a) masked rows KEEP check_number and invoice_number; NULL description, payee_address,
#       payee_id, payee_alias_id; payee_name = 'Private individual'.
#   (b) payroll: gross-pay rows show the employee name, but only when the source names the
#       employee (payroll_component = 'gross' and payee_raw present and not 'PAYROLL').
#       deduction, benefit, employer_contribution, net and unknown components are masked.
#       Gold computes this into is_masked, which is the source of truth for payroll, so the API
#       does not mask all payroll and does not apply payee_type checks to payroll rows.
# Previous policy (flip all three back to restore it): masked check/invoice NULL; all payroll masked.
MASKED_RETURN_CHECK_AND_INVOICE = True
PAYROLL_MASKED_BY_DEFAULT = False
PAYROLL_SKIP_PAYEE_TYPE_CHECK = True

# Fields that are always nulled on masked rows. payee_alias_id / payee_public_id are never selected.
MASKED_NULL_FIELDS = ["description", "payee_address", "payee_id"] + (
    [] if MASKED_RETURN_CHECK_AND_INVOICE else ["check_number", "invoice_number"])


def type_sql(cols: set[str]) -> str:
    """SQL expression for the transaction type (constant until gold adds the column)."""
    if TRANSACTION_TYPE_COLUMN in cols:
        return TRANSACTION_TYPE_COLUMN
    return f"'{DEFAULT_TRANSACTION_TYPE}'::text"


def masked_sql(cols: set[str]) -> str:
    """Defense in depth, driven by the masking policy constants above.

    Masked if gold's is_masked says so (or is null), if the name is the placeholder or null,
    if payee_type is individual, unknown or null, or (live policy) if the row is payroll."""
    parts = ["payee_name IS NULL", "payee_name = %(masked_name)s"]
    parts.append("COALESCE(is_masked, true)")  # null flag fails closed
    has_type = TRANSACTION_TYPE_COLUMN in cols
    is_payroll = f"COALESCE(lower({TRANSACTION_TYPE_COLUMN}), '') = '{PAYROLL}'" if has_type else "false"
    for c in ("payee_type", "payee_kind"):
        if c in cols:
            chk = f"COALESCE(lower({c}), 'unknown') IN ('individual', 'unknown')"
            if PAYROLL_SKIP_PAYEE_TYPE_CHECK and has_type:
                parts.append(f"(NOT ({is_payroll}) AND {chk})")
            else:
                parts.append(chk)
    if PAYROLL_MASKED_BY_DEFAULT and has_type:
        parts.append(f"({is_payroll})")
    return "(" + " OR ".join(parts) + ")"


def select_columns(cols: set[str], addr_cols: list[str]) -> str:
    m = masked_sql(cols)
    out = [
        "transaction_id", "government_unit_id", "government_unit_name", "government_unit_type",
        "transaction_date", "fiscal_year",
        f"CASE WHEN {m} THEN %(masked_name)s ELSE payee_name END AS payee_name",
        "payee_type",
        f"CASE WHEN {m} THEN NULL ELSE payee_id END AS payee_id",
        f"{m} AS is_masked",
        "amount", "COALESCE(currency, 'USD') AS currency",
        "fund_code", "fund_name", "department_code", "department_name",
        "account_code", "account_name", "ucoa_code",
        ("check_number" if MASKED_RETURN_CHECK_AND_INVOICE
         else f"CASE WHEN {m} THEN NULL ELSE check_number END AS check_number"),
        "payment_method",
        f"CASE WHEN {m} THEN NULL ELSE description END AS description",
        "source_channel", "source_document_id", "source_url",
        "COALESCE(dq_flags, '{}') AS dq_flags",
    ]
    if "payee_address" in cols:
        out.append(f"CASE WHEN {m} THEN NULL ELSE payee_address END AS payee_address")
    else:
        out.append("NULL::text AS payee_address")
    out.append(f"{type_sql(cols)} AS transaction_type")
    # payroll_component (gross / deduction / benefit / ...): a category, not an identifier.
    out.append("payroll_component" if "payroll_component" in cols else "NULL::text AS payroll_component")
    if "invoice_number" not in cols:
        out.append("NULL::text AS invoice_number")
    elif MASKED_RETURN_CHECK_AND_INVOICE:
        out.append("invoice_number")
    else:
        out.append(f"CASE WHEN {m} THEN NULL ELSE invoice_number END AS invoice_number")
    return ", ".join(out)


ORDER_SQL = "ORDER BY (transaction_date IS NULL), transaction_date DESC, transaction_id DESC"


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: list[dict] | None = None):
        self.status, self.code, self.message, self.details = status, code, message, details or []


def error_response(status: int, code: str, message: str, details: list[dict] | None = None) -> JSONResponse:
    body: dict[str, Any] = {"error": {"code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    return JSONResponse(status_code=status, content=body)


# ---------------------------------------------------------------- cursor helpers
def _fingerprint(filters: dict[str, Any]) -> str:
    canon = json.dumps(filters, sort_keys=True, default=str)
    return hashlib.sha256(canon.encode()).hexdigest()[:16]


def encode_cursor(d: date | None, tid: str, fp: str) -> str:
    raw = json.dumps({"v": CURSOR_VERSION, "d": d.isoformat() if d else None, "id": tid, "f": fp},
                     separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str, fp: str) -> tuple[date | None, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        obj = json.loads(base64.urlsafe_b64decode(padded.encode()))
        if obj.get("v") != CURSOR_VERSION or not isinstance(obj.get("id"), str):
            raise ValueError
        d = date.fromisoformat(obj["d"]) if obj.get("d") is not None else None
        tid = obj["id"]
    except Exception:
        raise ApiError(400, "invalid_cursor", "The cursor is not valid. Start again without a cursor.")
    if obj.get("f") != fp:
        raise ApiError(400, "cursor_filter_mismatch",
                       "The cursor was created with different filters. Start again without a cursor.")
    return d, tid


def like_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ---------------------------------------------------------------- app / pool
def resolve_relation(pool: ConnectionPool) -> None:
    """Pick the first of GOLD_TABLES that exists (new name first, deprecated alias second)."""
    global GOLD_TABLE, GOLD_RELATION
    with pool.connection() as conn:
        found = {r["table_name"] for r in conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = %s AND table_name = ANY(%s)",
            (GOLD_SCHEMA, list(GOLD_TABLES))).fetchall()}
    for name in GOLD_TABLES:
        if name in found:
            GOLD_TABLE, GOLD_RELATION = name, f"{GOLD_SCHEMA}.{name}"
            return
    GOLD_TABLE, GOLD_RELATION = GOLD_TABLES[0], f"{GOLD_SCHEMA}.{GOLD_TABLES[0]}"


def load_columns(pool: ConnectionPool) -> tuple[set[str], list[str]]:
    resolve_relation(pool)
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s",
            (GOLD_SCHEMA, GOLD_TABLE)
        ).fetchall()
    cols = {r["column_name"] for r in rows}
    missing = [c for c in GOLD_COLUMNS if c not in cols]
    if missing:
        raise RuntimeError(f"{GOLD_RELATION} is missing contract columns: {missing}")
    return cols, []


@asynccontextmanager
async def lifespan(app: FastAPI):
    dsn = os.environ.get("ML_API_DSN")
    app.state.pool = None
    app.state.cols = None
    if dsn:
        app.state.pool = ConnectionPool(
            dsn, min_size=0, max_size=int(os.environ.get("ML_API_POOL_MAX", "5")),
            kwargs={"row_factory": dict_row, "options": "-c default_transaction_read_only=on "
                                                       "-c statement_timeout=15000"},
            open=True,
        )
    yield
    if app.state.pool is not None:
        app.state.pool.close()


app = FastAPI(lifespan=lifespan, docs_url="/docs", redoc_url=None, openapi_url="/openapi.json")


def custom_openapi():
    # Serve the hand-written contract instead of FastAPI's generated one.
    if app.openapi_schema is None:
        app.openapi_schema = yaml.safe_load(SPEC_PATH.read_text())
    return app.openapi_schema


app.openapi = custom_openapi  # type: ignore[method-assign]


@app.exception_handler(ApiError)
async def api_error_handler(_: Request, exc: ApiError):
    return error_response(exc.status, exc.code, exc.message, exc.details)


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    details = [{"field": ".".join(str(p) for p in e.get("loc", []) if p != "query"), "issue": e.get("msg", "")}
               for e in exc.errors()]
    return error_response(422, "validation_error", "One or more parameters are invalid.", details)


@app.exception_handler(psycopg.Error)
async def db_error_handler(_: Request, exc: psycopg.Error):
    return error_response(503, "database_unavailable", "The database is unavailable.")


@app.exception_handler(Exception)
async def generic_handler(_: Request, exc: Exception):
    return error_response(500, "internal_error", "Unexpected server error.")


def _parse_amount(name: str, value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        d = Decimal(value)
        if not d.is_finite():
            raise InvalidOperation
        return d
    except (InvalidOperation, ValueError):
        raise ApiError(422, "validation_error", "One or more parameters are invalid.",
                       [{"field": name, "issue": "must be a decimal number"}])


def build_query(filters: dict[str, Any], cursor: tuple[date | None, str] | None, limit: int,
                cols: set[str], addr_cols: list[str]):
    where: list[str] = []
    params: dict[str, Any] = {"masked_name": MASKED_PAYEE_NAME, "fetch": limit + 1}

    units = filters.get("government_unit") or []
    if units:
        # government_unit_id is text (e.g. 'mn-ramsey-county'); match id or exact name.
        where.append("(government_unit_id = ANY(%(units)s) OR lower(government_unit_name) = ANY(%(unit_names)s))")
        params["units"] = list(units)
        params["unit_names"] = [u.lower() for u in units]
    if filters.get("date_from"):
        where.append("transaction_date >= %(date_from)s")
        params["date_from"] = filters["date_from"]
    if filters.get("date_to"):
        where.append("transaction_date <= %(date_to)s")
        params["date_to"] = filters["date_to"]
    if filters.get("amount_min") is not None:
        where.append("amount >= %(amount_min)s")
        params["amount_min"] = filters["amount_min"]
    if filters.get("amount_max") is not None:
        where.append("amount <= %(amount_max)s")
        params["amount_max"] = filters["amount_max"]
    if filters.get("payee"):
        # Masked rows never match: the filter cannot reveal a private individual's name.
        where.append(f"(NOT {masked_sql(cols)} AND payee_name ILIKE %(payee)s ESCAPE '\\')")
        params["payee"] = "%" + like_escape(filters["payee"]) + "%"
    if filters.get("fund"):
        where.append("(fund_code = %(fund)s OR lower(fund_name) = lower(%(fund)s))")
        params["fund"] = filters["fund"]
    types = filters.get("transaction_type") or []
    if types:
        if TRANSACTION_TYPE_COLUMN in cols:
            where.append(f"{TRANSACTION_TYPE_COLUMN} = ANY(%(types)s)")
            params["types"] = list(types)
        elif DEFAULT_TRANSACTION_TYPE not in types:
            where.append("false")  # gold has payments only until the column lands
    if filters.get("department"):
        where.append("(department_code = %(department)s OR lower(department_name) = lower(%(department)s))")
        params["department"] = filters["department"]

    if cursor is not None:
        cd, cid = cursor
        params["c_id"] = cid
        if cd is None:
            where.append("(transaction_date IS NULL AND transaction_id < %(c_id)s)")
        else:
            params["c_date"] = cd
            where.append("((transaction_date IS NOT NULL AND (transaction_date, transaction_id) < "
                         "(%(c_date)s::date, %(c_id)s::text)) OR transaction_date IS NULL)")

    sql = f"SELECT {select_columns(cols, addr_cols)} FROM {GOLD_RELATION}"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += f" {ORDER_SQL} LIMIT %(fetch)s"
    return sql, params


# Explicit response allowlist: only these keys are ever returned, so extra gold columns
# (payee_alias_id, payee_public_id, raw names, ...) cannot leak even if gold adds them.
RESPONSE_FIELDS = (
    "transaction_id", "government_unit", "transaction_date", "fiscal_year", "transaction_type",
    "payee_name", "payee_type", "payee_id", "is_masked", "payee_address",
    "fund_code", "fund_name", "department_code", "department_name",
    "account_code", "account_name", "ucoa_code", "amount", "currency",
    "check_number", "invoice_number", "payment_method", "description",
    "source_channel", "source_document_id", "source_url", "dq_flags",
    "payroll_component",
)


def serialize(row: dict[str, Any], addr_cols: list[str] | None = None) -> dict[str, Any]:
    masked = bool(row["is_masked"])
    out = {
        "transaction_id": row["transaction_id"],
        "government_unit": {"id": row["government_unit_id"], "name": row["government_unit_name"],
                            "type": row["government_unit_type"]},
        "transaction_date": row["transaction_date"].isoformat() if row["transaction_date"] else None,
        "fiscal_year": row["fiscal_year"],
        "transaction_type": row["transaction_type"],
        "payee_name": MASKED_PAYEE_NAME if masked else row["payee_name"],
        "payee_type": row["payee_type"],
        "payee_id": None if masked else row["payee_id"],
        "is_masked": masked,
        "payee_address": None if masked else row["payee_address"],
        "fund_code": row["fund_code"],
        "fund_name": row["fund_name"],
        "department_code": row["department_code"],
        "department_name": row["department_name"],
        "account_code": row["account_code"],
        "account_name": row["account_name"],
        "ucoa_code": row["ucoa_code"],
        "amount": None if row["amount"] is None else f"{Decimal(row['amount']):.2f}",
        "currency": row["currency"].strip(),
        "check_number": None if (masked and not MASKED_RETURN_CHECK_AND_INVOICE) else row["check_number"],
        "invoice_number": None if (masked and not MASKED_RETURN_CHECK_AND_INVOICE) else row["invoice_number"],
        "payment_method": row["payment_method"],
        "description": None if masked else row["description"],
        "source_channel": row["source_channel"],
        "source_document_id": row["source_document_id"],
        "source_url": row["source_url"],
        "dq_flags": list(row["dq_flags"] or []),
        "payroll_component": row.get("payroll_component"),
    }
    if masked:
        out["payee_id"] = None  # masked rows never carry any payee identifier
    return {k: out[k] for k in RESPONSE_FIELDS}


@app.get("/v1/transactions")
def list_transactions(
    request: Request,
    government_unit: Annotated[list[str] | None, Query()] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    amount_min: str | None = None,
    amount_max: str | None = None,
    payee: Annotated[str | None, Query(min_length=2, max_length=200)] = None,
    fund: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    department: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    transaction_type: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    if government_unit and len(government_unit) > 20:
        raise ApiError(422, "validation_error", "Too many government_unit values (max 20).")
    for u in government_unit or []:
        if not 1 <= len(u) <= 200:
            raise ApiError(422, "validation_error", "government_unit must be 1-200 characters.")
    if any(t not in TRANSACTION_TYPES for t in (transaction_type or [])):
        raise ApiError(422, "validation_error", "One or more parameters are invalid.",
                       [{"field": "transaction_type",
                         "issue": f"must be one of: {', '.join(TRANSACTION_TYPES)}"}])
    amin, amax = _parse_amount("amount_min", amount_min), _parse_amount("amount_max", amount_max)
    if date_from and date_to and date_from > date_to:
        raise ApiError(400, "invalid_parameter", "date_from must be on or before date_to.")
    if amin is not None and amax is not None and amin > amax:
        raise ApiError(400, "invalid_parameter", "amount_min must be less than or equal to amount_max.")

    filters = {
        "government_unit": sorted(government_unit) if government_unit else None,
        "date_from": date_from, "date_to": date_to, "amount_min": amin, "amount_max": amax,
        "payee": payee, "fund": fund, "department": department,
        "transaction_type": sorted(set(transaction_type)) if transaction_type else None,
    }
    fp = _fingerprint(filters)
    cur = decode_cursor(cursor, fp) if cursor else None

    pool = request.app.state.pool
    if pool is None:
        raise ApiError(503, "database_unavailable", "ML_API_DSN is not configured.")
    if request.app.state.cols is None:
        try:
            request.app.state.cols = load_columns(pool)
        except RuntimeError:
            raise ApiError(503, "gold_contract_mismatch",
                           f"{GOLD_RELATION} does not match the expected column contract.")
    cols, addr_cols = request.app.state.cols

    sql, params = build_query(filters, cur, limit, cols, addr_cols)
    with pool.connection() as conn:
        rows = conn.execute(sql, params).fetchall()

    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = None
    if has_more and rows:
        last = rows[-1]
        next_cursor = encode_cursor(last["transaction_date"], last["transaction_id"], fp)
    return {"data": [serialize(r, addr_cols) for r in rows],
            "pagination": {"limit": limit, "next_cursor": next_cursor, "has_more": has_more}}
