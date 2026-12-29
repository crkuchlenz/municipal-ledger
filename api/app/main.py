"""Municipal Ledger read-only transactions API (PoC stub).

GET /v1/transactions over gold.transaction_public, keyset pagination, private-individual payees masked.
Column contract: ML Analytics Engineering's dbt model dbt/models/gold/transaction_public.sql.
Connects as the ml_api_ro role using the DSN in ML_API_DSN. Run bound to localhost only:
    uvicorn app.main:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import base64
import contextvars
import hashlib
import json
import logging
import os
import random
import time
import uuid
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Any, cast

import psycopg
import yaml
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from app import masking
from app.masking import MASKED_PAYEE_NAME

DEFAULT_LIMIT = 100
MAX_LIMIT = 1000
CURSOR_VERSION = 2  # v2: transaction_id is text (md5 surrogate key)
SPEC_PATH = Path(__file__).resolve().parent.parent / "openapi.yaml"

# Columns of gold.transaction_public, gold contract v1 (33 columns; see api/gold_contract_v1.json and
# dbt/models/gold/_gold__models.yml). The deprecated duplicate flag was removed by RC-03.
GOLD_CONTRACT_COLUMNS = [
    "transaction_id",
    "government_unit_id",
    "government_unit_name",
    "government_unit_type",
    "transaction_type",
    "payroll_component",
    "transaction_date",
    "fiscal_year",
    "fiscal_period",
    "payee_name",
    "payee_type",
    "is_masked",
    "payee_id",
    "payee_alias_id",
    "payee_address",
    "amount",
    "currency",
    "fund_code",
    "fund_name",
    "department_code",
    "department_name",
    "account_code",
    "account_name",
    "ucoa_code",
    "check_number",
    "payment_method",
    "description",
    "is_sensitive_context",
    "invoice_number",
    "source_channel",
    "source_document_id",
    "source_url",
    "dq_flags",
]
# Privacy-critical contract columns that must exist even when a few descriptive columns are absent.
# is_sensitive_context is required so the API can null description on sensitive rows (fail closed).
# payroll_component is required so the second payroll masking check can fail closed.
PRIVACY_COLUMNS = [
    "is_sensitive_context",
    "payroll_component",
]
# Columns the API needs to answer safely. is_masked is required: without it the API cannot tell
# masked rows apart and refuses to serve (503 gold_contract_mismatch).
GOLD_COLUMNS = [
    "transaction_id",
    "government_unit_id",
    "government_unit_name",
    "government_unit_type",
    "transaction_date",
    "fiscal_year",
    "payee_name",
    "payee_type",
    "is_masked",
    "payee_id",
    "amount",
    "currency",
    "fund_code",
    "fund_name",
    "department_code",
    "department_name",
    "account_code",
    "account_name",
    "ucoa_code",
    "check_number",
    "payment_method",
    "description",
    "source_channel",
    "source_document_id",
    "source_url",
    "dq_flags",
]
# payee_alias_id exists in gold but is never selected or returned (no payee linkage keys), by the API
# or by the Parquet export.

# ---------------------------------------------------------------- gold names
# Constants so a rename in dbt is a one-line change.
GOLD_SCHEMA = "gold"
# The API reads only gold.transaction_public (architect, Dec 13 2026 ~22:03 CT: the
# gold.payment_public fallback is dropped; nothing has consumed v1 yet).
GOLD_TABLE = "transaction_public"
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
# Second payroll check (architect, Dec 13 2026 ~22:03 CT), defense in depth:
#   mask any payroll row whose payroll_component is not 'gross' (NULL included),
#   UNLESS payee_type = 'aggregate' (Ramsey rows whose payee is literally 'Payroll': not a person,
#   shown as payee_name 'Payroll'). Gold's is_masked stays authoritative the other way:
#   is_masked true (or null) always masks, aggregate rows included.
#   If gold has no payroll_component column, every payroll row counts as non-gross (fails closed).
PAYROLL_MASK_NON_GROSS_COMPONENT = True
PAYROLL_COMPONENT_COLUMN = "payroll_component"
# Sensitive context (CONTRACT_NOTES round 3, 22:04 CT; pending DQ sign-off): description is ALWAYS
# NULL when gold's is_sensitive_context is true, even on unmasked rows. Defense in depth: the API
# nulls it too when the column exists.
SENSITIVE_CONTEXT_NULLS_DESCRIPTION = True
SENSITIVE_CONTEXT_COLUMN = "is_sensitive_context"
AGGREGATE_PAYEE_TYPE = "aggregate"

# Fields that are always nulled on masked rows. payee_alias_id / payee_public_id are never selected.
MASKED_NULL_FIELDS = ["description", "payee_address", "payee_id"] + (
    [] if MASKED_RETURN_CHECK_AND_INVOICE else ["check_number", "invoice_number"]
)


def type_sql(cols: set[str]) -> str:
    """SQL expression for the transaction type (constant until gold adds the column)."""
    if TRANSACTION_TYPE_COLUMN in cols:
        return TRANSACTION_TYPE_COLUMN
    return f"'{DEFAULT_TRANSACTION_TYPE}'::text"


def masked_sql(cols: set[str]) -> str:
    """Second-layer masking expression, shared with the Parquet exporter (app/masking.py)."""
    return masking.masked_sql(cols)


def select_columns(cols: set[str]) -> str:
    m = masked_sql(cols)
    out = [
        "transaction_id",
        "government_unit_id",
        "government_unit_name",
        "government_unit_type",
        "transaction_date",
        "fiscal_year",
        f"CASE WHEN {m} THEN %(masked_name)s ELSE payee_name END AS payee_name",
        "payee_type",
        f"CASE WHEN {m} THEN NULL ELSE payee_id END AS payee_id",
        f"{m} AS is_masked",
        "amount",
        "COALESCE(currency, 'USD') AS currency",
        "fund_code",
        "fund_name",
        "department_code",
        "department_name",
        "account_code",
        "account_name",
        "ucoa_code",
        (
            "check_number"
            if MASKED_RETURN_CHECK_AND_INVOICE
            else f"CASE WHEN {m} THEN NULL ELSE check_number END AS check_number"
        ),
        "payment_method",
        (
            f"CASE WHEN {m} OR COALESCE({SENSITIVE_CONTEXT_COLUMN}, false) THEN NULL ELSE description END AS description"
            if SENSITIVE_CONTEXT_NULLS_DESCRIPTION and SENSITIVE_CONTEXT_COLUMN in cols
            else f"CASE WHEN {m} THEN NULL ELSE description END AS description"
        ),
        "source_channel",
        "source_document_id",
        "source_url",
        "COALESCE(dq_flags, '{}') AS dq_flags",
    ]
    if "payee_address" in cols:
        out.append(f"CASE WHEN {m} THEN NULL ELSE payee_address END AS payee_address")
    else:
        out.append("NULL::text AS payee_address")
    out.append(f"{type_sql(cols)} AS transaction_type")
    # payroll_component (gross / deduction / benefit / ...): a category, not an identifier.
    out.append("payroll_component" if "payroll_component" in cols else "NULL::text AS payroll_component")
    out.append(
        f"COALESCE({SENSITIVE_CONTEXT_COLUMN}, false) AS is_sensitive_context"
        if SENSITIVE_CONTEXT_COLUMN in cols
        else "NULL::boolean AS is_sensitive_context"
    )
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


# ---------------------------------------------------------------- request id + safe logging
# Logs carry only: request id, exception class, SQLSTATE, retry count. Never the DSN, password,
# query parameter values (the payee filter can hold names) or row data.
log = logging.getLogger("ml_api")
request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
RETRY_BACKOFF_RANGE = (0.2, 0.5)
RETRY_AFTER_SECONDS = 30


class StripQueryString(logging.Filter):
    """Drop query strings from uvicorn access logs (they can contain payee names)."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and "?" in args[2]:
            mutable = list(args)
            mutable[2] = args[2].split("?", 1)[0]
            record.args = tuple(mutable)
        return True


logging.getLogger("uvicorn.access").addFilter(StripQueryString())


def error_response(
    status: int, code: str, message: str, details: list[dict] | None = None, headers: dict[str, str] | None = None
) -> JSONResponse:
    body: dict[str, Any] = {"error": {"code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    rid = request_id_var.get()
    if rid:
        body["error"]["request_id"] = rid
    hdrs = dict(headers or {})
    if rid:
        hdrs["X-Request-Id"] = rid
    return JSONResponse(status_code=status, content=body, headers=hdrs)


class GoldMissing(Exception):
    """gold.transaction_public does not exist (e.g. mid-swap during a dbt rebuild)."""


class GoldContractMismatch(Exception):
    """gold.transaction_public exists but lacks contract columns. Not retried."""


# SQLSTATEs treated as temporary.
RETRYABLE_SQLSTATES = {
    "42P01",  # undefined_table: gold dropped/renamed during a swap
    "57014",  # query_canceled: statement_timeout while queued behind a gold swap lock
    "25P03",  # idle_in_transaction_session_timeout: connection killed while idle in a transaction
    "08000",
    "08003",
    "08006",
    "08001",
    "08004",  # connection failures
    "57P04",  # database dropped
    "40001",  # serialization_failure
    "40P01",  # deadlock_detected
    "55P03",  # lock_not_available
    "57P01",  # admin_shutdown
    "57P02",  # crash_shutdown
    "57P03",  # cannot_connect_now
}
REBUILD_SQLSTATES = {"42P01", "55P03", "57014"}


def sqlstate_of(exc: BaseException) -> str | None:
    return getattr(exc, "sqlstate", None)


def is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError)) and sqlstate_of(exc) is None:
        return True  # closed/broken connection, no SQLSTATE
    if isinstance(exc, GoldMissing):
        return True
    if isinstance(exc, GoldContractMismatch):
        return False
    if isinstance(exc, PoolTimeout):
        return True
    if isinstance(exc, psycopg.OperationalError):
        state = sqlstate_of(exc)
        # Connection failures carry no SQLSTATE (or class 08); otherwise check the list.
        return state is None or state.startswith("08") or state in RETRYABLE_SQLSTATES
    if isinstance(exc, psycopg.Error):
        return (sqlstate_of(exc) or "") in RETRYABLE_SQLSTATES
    return False


def is_rebuilding(exc: BaseException) -> bool:
    return isinstance(exc, GoldMissing) or (sqlstate_of(exc) or "") in REBUILD_SQLSTATES


def log_db_error(exc: BaseException, attempt: int, outcome: str) -> None:
    state = "gold_missing" if isinstance(exc, GoldMissing) else (sqlstate_of(exc) or "-")
    log.warning(
        "db_error request_id=%s exc=%s sqlstate=%s attempt=%d outcome=%s",
        request_id_var.get(),
        type(exc).__name__,
        state,
        attempt,
        outcome,
    )


def unavailable_response(exc: BaseException) -> JSONResponse:
    headers = {"Retry-After": str(RETRY_AFTER_SECONDS)}
    if is_rebuilding(exc):
        return error_response(
            503, "gold_rebuilding", "The transactions table is being rebuilt. Retry later.", headers=headers
        )
    return error_response(503, "database_unavailable", "The database is unavailable. Retry later.", headers=headers)


# ---------------------------------------------------------------- cursor helpers
def _fingerprint(filters: dict[str, Any]) -> str:
    canon = json.dumps(filters, sort_keys=True, default=str)
    return hashlib.sha256(canon.encode()).hexdigest()[:16]


def encode_cursor(d: date | None, tid: str, fp: str) -> str:
    raw = json.dumps(
        {"v": CURSOR_VERSION, "d": d.isoformat() if d else None, "id": tid, "f": fp}, separators=(",", ":")
    )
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
        raise ApiError(400, "invalid_cursor", "The cursor is not valid. Start again without a cursor.") from None
    if obj.get("f") != fp:
        raise ApiError(
            400,
            "cursor_filter_mismatch",
            "The cursor was created with different filters. Start again without a cursor.",
        )
    return d, tid


def like_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ---------------------------------------------------------------- app / pool
def load_columns(pool: ConnectionPool) -> set[str]:
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema = %s AND table_name = %s",
            (GOLD_SCHEMA, GOLD_TABLE),
        ).fetchall()
    cols = {str(r["column_name"]) for r in cast(list[dict[str, Any]], rows)}
    if not cols:
        raise GoldMissing(GOLD_RELATION)
    missing = [c for c in GOLD_COLUMNS + PRIVACY_COLUMNS if c not in cols]
    if missing:
        raise GoldContractMismatch(f"{GOLD_RELATION} is missing contract columns: {missing}")
    return cols


def run_query(pool: ConnectionPool, cols_cached, sql_builder, limit: int):
    """Load columns if needed and run the query, retrying once on temporary database errors."""
    attempt = 0
    while True:
        attempt += 1
        try:
            # Always refresh the gold column set so a rebuild that adds or drops columns is
            # visible without restarting the process.
            cols = load_columns(pool)
            sql, params = sql_builder(cols)
            with pool.connection() as conn:
                rows = conn.execute(sql, params).fetchall()
            return cols, rows
        except (psycopg.Error, psycopg.InterfaceError, PoolTimeout, GoldMissing) as exc:
            if attempt == 1 and is_retryable(exc):
                log_db_error(exc, attempt, "retrying")
                time.sleep(random.uniform(*RETRY_BACKOFF_RANGE))
                continue
            raise


@asynccontextmanager
async def lifespan(app: FastAPI):
    dsn = os.environ.get("ML_API_DSN")
    app.state.pool = None
    app.state.cols = None
    if dsn:
        app.state.pool = ConnectionPool(
            dsn,
            min_size=0,
            max_size=int(os.environ.get("ML_API_POOL_MAX", "5")),
            kwargs={
                "row_factory": dict_row,
                "autocommit": True,
                # Session settings via startup options, so they apply in autocommit mode too.
                # random_page_cost=1.1 is NOT set here: RC-05 sets it on the ml_api_ro role itself
                # (platform/db/init/02-roles-and-grants.sh), together with jit=off and
                # idle_in_transaction_session_timeout=5s.
                "options": "-c default_transaction_read_only=on -c statement_timeout=15000",
            },
            # Discard connections that died (e.g. idle_in_transaction_session_timeout, restart).
            check=ConnectionPool.check_connection,
            open=True,
        )
    yield
    if app.state.pool is not None:
        app.state.pool.close()


EXPORT_MANIFEST_PATH = Path(
    os.environ.get("ML_EXPORT_MANIFEST", str(Path(__file__).resolve().parents[2] / "data/exports/ramsey/manifest.json"))
)
API_VERSION = "1.0.0"
CONTRACT_VERSION = "1"

app = FastAPI(
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    title="Municipal Ledger Transactions API",
    version=API_VERSION,
)


def custom_openapi():
    # Serve the hand-written contract instead of FastAPI's generated one.
    if app.openapi_schema is None:
        app.openapi_schema = yaml.safe_load(SPEC_PATH.read_text())
    return app.openapi_schema


app.openapi = custom_openapi  # type: ignore[method-assign]


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    rid = uuid.uuid4().hex
    token = request_id_var.set(rid)
    try:
        response = await call_next(request)
    finally:
        request_id_var.reset(token)
    response.headers.setdefault("X-Request-Id", rid)
    return response


@app.exception_handler(ApiError)
async def api_error_handler(_: Request, exc: ApiError):
    return error_response(exc.status, exc.code, exc.message, exc.details)


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    details = [
        {"field": ".".join(str(p) for p in e.get("loc", []) if p != "query"), "issue": e.get("msg", "")}
        for e in exc.errors()
    ]
    return error_response(422, "validation_error", "One or more parameters are invalid.", details)


@app.exception_handler(psycopg.Error)
async def db_error_handler(_: Request, exc: psycopg.Error):
    log_db_error(exc, 2 if is_retryable(exc) else 1, "failed")
    if isinstance(exc, (psycopg.ProgrammingError, psycopg.DataError)) and not is_retryable(exc):
        # Query bugs are server errors, not outages.
        return error_response(500, "internal_error", "Unexpected server error.")
    return unavailable_response(exc)


@app.exception_handler(PoolTimeout)
async def pool_timeout_handler(_: Request, exc: PoolTimeout):
    log_db_error(exc, 2, "failed")
    return unavailable_response(exc)


@app.exception_handler(GoldMissing)
async def gold_missing_handler(_: Request, exc: GoldMissing):
    log_db_error(exc, 2, "failed")
    return unavailable_response(exc)


@app.exception_handler(GoldContractMismatch)
async def gold_mismatch_handler(_: Request, exc: GoldContractMismatch):
    log.warning("gold_contract_mismatch request_id=%s relation=%s", request_id_var.get(), GOLD_RELATION)
    return error_response(
        503, "gold_contract_mismatch", f"{GOLD_RELATION} does not match the expected column contract."
    )


@app.exception_handler(Exception)
async def generic_handler(_: Request, exc: Exception):
    log.error("internal_error request_id=%s exc=%s", request_id_var.get(), type(exc).__name__)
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
        raise ApiError(
            422,
            "validation_error",
            "One or more parameters are invalid.",
            [{"field": name, "issue": "must be a decimal number"}],
        ) from None


def _split_values(filters: dict[str, Any], cols: set[str]) -> tuple[str | None, list[Any], list[str]]:
    """Decide how fiscal_year / transaction_type filters are applied.

    Returns (split_column, split_values, other_predicates_markers).
    - One value: scalar `col = $n` so the planner uses gold_tp_fy_keyset_idx / gold_tp_type_keyset_idx
      (`= ANY` skipped those indexes: 241 ms vs 0.08 ms, AE EXPLAIN).
    - Several values of one filter: UNION ALL of one keyset query per value.
    - Several values of BOTH: split on transaction_type (at most 6 values) and apply
      `fiscal_year = ANY(...)` inside each branch (fallback, documented in API_DESIGN_NOTES.md).
    """
    fys = list(filters.get("fiscal_year") or [])
    types = list(filters.get("transaction_type") or []) if TRANSACTION_TYPE_COLUMN in cols else []
    if len(types) > 1:
        return TRANSACTION_TYPE_COLUMN, types, []
    if len(fys) > 1:
        return "fiscal_year", fys, []
    return None, [], []


def build_query(filters: dict[str, Any], cursor: tuple[date | None, str] | None, limit: int, cols: set[str]):
    base_where: list[str] = []
    params: dict[str, Any] = {"masked_name": MASKED_PAYEE_NAME, "fetch": limit + 1}

    units = filters.get("government_unit") or []
    if units:
        # government_unit_id is text (e.g. 'mn-ramsey-county'); match id or exact name.
        base_where.append("(government_unit_id = ANY(%(units)s) OR lower(government_unit_name) = ANY(%(unit_names)s))")
        params["units"] = list(units)
        params["unit_names"] = [u.lower() for u in units]
    if filters.get("date_from"):
        base_where.append("transaction_date >= %(date_from)s")
        params["date_from"] = filters["date_from"]
    if filters.get("date_to"):
        base_where.append("transaction_date <= %(date_to)s")
        params["date_to"] = filters["date_to"]
    if filters.get("amount_min") is not None:
        base_where.append("amount >= %(amount_min)s")
        params["amount_min"] = filters["amount_min"]
    if filters.get("amount_max") is not None:
        base_where.append("amount <= %(amount_max)s")
        params["amount_max"] = filters["amount_max"]
    if filters.get("payee"):
        # Masked rows never match: the filter cannot reveal a private individual's name.
        base_where.append(f"(NOT {masked_sql(cols)} AND payee_name ILIKE %(payee)s ESCAPE '\\')")
        params["payee"] = "%" + like_escape(filters["payee"]) + "%"
    if filters.get("fund"):
        base_where.append("(fund_code = %(fund)s OR lower(fund_name) = lower(%(fund)s))")
        params["fund"] = filters["fund"]
    if filters.get("department"):
        base_where.append("(department_code = %(department)s OR lower(department_name) = lower(%(department)s))")
        params["department"] = filters["department"]

    fys = list(filters.get("fiscal_year") or [])
    types = list(filters.get("transaction_type") or [])
    has_type_col = TRANSACTION_TYPE_COLUMN in cols
    if types and not has_type_col and DEFAULT_TRANSACTION_TYPE not in types:
        base_where.append("false")  # gold has payments only until the column lands
    split_col, split_vals, _ = _split_values(filters, cols)
    if split_col != "fiscal_year" and fys:
        if len(fys) == 1:
            base_where.append("fiscal_year = %(fiscal_year)s")
            params["fiscal_year"] = fys[0]
        else:
            # fallback: both filters multi-valued; split on transaction_type
            base_where.append("fiscal_year = ANY(%(fiscal_years)s)")
            params["fiscal_years"] = fys
    if has_type_col and split_col != TRANSACTION_TYPE_COLUMN and len(types) == 1:
        base_where.append(f"{TRANSACTION_TYPE_COLUMN} = %(transaction_type)s")
        params["transaction_type"] = types[0]

    # Keyset branches. Order: (transaction_date IS NULL) ASC, transaction_date DESC, transaction_id DESC.
    # The index has mixed directions, so a single row comparison over all three columns is not
    # correct once undated rows exist: ((transaction_date IS NULL), transaction_date, transaction_id)
    # < (false, d, id) drops every undated row, because (true, NULL, id) < (false, ...) is false.
    # Instead each "null group" is its own branch with an equality on (transaction_date IS NULL),
    # which the index can use as a start condition:
    #   dated cursor:   group false after the cursor, then the whole undated group
    #   undated cursor: undated group with transaction_id < cursor id
    branches: list[list[str]] = []
    if cursor is None:
        branches.append([])
    else:
        cd, cid = cursor
        params["c_id"] = cid
        if cd is None:
            branches.append(["(transaction_date IS NULL) = true", "transaction_id < %(c_id)s"])
        else:
            params["c_date"] = cd
            branches.append(
                [
                    "(transaction_date IS NULL) = false",
                    "(transaction_date, transaction_id) < (%(c_date)s::date, %(c_id)s::text)",
                ]
            )
            branches.append(["(transaction_date IS NULL) = true"])

    value_branches: list[str | None] = [None]
    if split_col is not None:
        value_branches = []
        for k, v in enumerate(split_vals):
            params[f"split_{k}"] = v
            value_branches.append(f"{split_col} = %(split_{k})s")

    select = select_columns(cols)
    parts: list[str] = []
    for vb in value_branches:
        for kb in branches:
            w = list(base_where) + ([vb] if vb else []) + kb
            q = f"SELECT {select}, (transaction_date IS NULL) AS _null_group FROM {GOLD_RELATION}"
            if w:
                q += " WHERE " + " AND ".join(w)
            q += f" {ORDER_SQL} LIMIT %(fetch)s"
            parts.append(f"({q})")
    if len(parts) == 1:
        return parts[0][1:-1], params
    sql = (
        "SELECT * FROM (" + " UNION ALL ".join(parts) + ") AS u "
        "ORDER BY _null_group, transaction_date DESC, transaction_id DESC LIMIT %(fetch)s"
    )
    return sql, params


# Explicit response allowlist: only these keys are ever returned, so extra gold columns
# (payee_alias_id, payee_public_id, raw names, ...) cannot leak even if gold adds them.
RESPONSE_FIELDS = (
    "transaction_id",
    "government_unit",
    "transaction_date",
    "fiscal_year",
    "transaction_type",
    "payee_name",
    "payee_type",
    "payee_id",
    "is_masked",
    "payee_address",
    "fund_code",
    "fund_name",
    "department_code",
    "department_name",
    "account_code",
    "account_name",
    "ucoa_code",
    "amount",
    "currency",
    "check_number",
    "invoice_number",
    "payment_method",
    "description",
    "source_channel",
    "source_document_id",
    "source_url",
    "dq_flags",
    "payroll_component",
    "is_sensitive_context",
)


def serialize(row: dict[str, Any]) -> dict[str, Any]:
    masked = bool(row["is_masked"])
    out = {
        "transaction_id": row["transaction_id"],
        "government_unit": {
            "id": row["government_unit_id"],
            "name": row["government_unit_name"],
            "type": row["government_unit_type"],
        },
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
        "description": None
        if (masked or (SENSITIVE_CONTEXT_NULLS_DESCRIPTION and row.get("is_sensitive_context")))
        else row["description"],
        "source_channel": row["source_channel"],
        "source_document_id": row["source_document_id"],
        "source_url": row["source_url"],
        "dq_flags": list(row["dq_flags"] or []),
        "payroll_component": row.get("payroll_component"),
        "is_sensitive_context": row.get("is_sensitive_context"),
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
    fiscal_year: Annotated[list[int] | None, Query()] = None,
    transaction_type: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
):
    if government_unit and len(government_unit) > 20:
        raise ApiError(422, "validation_error", "Too many government_unit values (max 20).")
    for u in government_unit or []:
        if not 1 <= len(u) <= 200:
            raise ApiError(422, "validation_error", "government_unit must be 1-200 characters.")
    for year in fiscal_year or []:
        if year < -2147483648 or year > 2147483647:
            raise ApiError(
                422,
                "validation_error",
                "One or more parameters are invalid.",
                [{"field": "fiscal_year", "issue": "must be a 32-bit integer"}],
            )
    if any(t not in TRANSACTION_TYPES for t in (transaction_type or [])):
        raise ApiError(
            422,
            "validation_error",
            "One or more parameters are invalid.",
            [{"field": "transaction_type", "issue": f"must be one of: {', '.join(TRANSACTION_TYPES)}"}],
        )
    amin, amax = _parse_amount("amount_min", amount_min), _parse_amount("amount_max", amount_max)
    if date_from and date_to and date_from > date_to:
        raise ApiError(400, "invalid_parameter", "date_from must be on or before date_to.")
    if amin is not None and amax is not None and amin > amax:
        raise ApiError(400, "invalid_parameter", "amount_min must be less than or equal to amount_max.")

    filters = {
        "government_unit": sorted(government_unit) if government_unit else None,
        "date_from": date_from,
        "date_to": date_to,
        "amount_min": amin,
        "amount_max": amax,
        "payee": payee,
        "fund": fund,
        "department": department,
        "transaction_type": sorted(set(transaction_type)) if transaction_type else None,
        "fiscal_year": sorted(set(fiscal_year)) if fiscal_year else None,
    }
    fp = _fingerprint(filters)
    cur = decode_cursor(cursor, fp) if cursor else None

    pool = request.app.state.pool
    if pool is None:
        raise ApiError(503, "database_unavailable", "ML_API_DSN is not configured.")

    def _build(cols: set[str]):
        return build_query(filters, cur, limit, cols)

    cols, rows = run_query(pool, request.app.state.cols, _build, limit)
    request.app.state.cols = cols

    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = None
    if has_more and rows:
        last = rows[-1]
        next_cursor = encode_cursor(last["transaction_date"], last["transaction_id"], fp)
    return {
        "data": [serialize(r) for r in rows],
        "pagination": {"limit": limit, "next_cursor": next_cursor, "has_more": has_more},
    }


# ---------------------------------------------------------------- health and metadata
def _gold_status(pool: ConnectionPool | None) -> tuple[str, set[str] | None]:
    """Return (status, columns). Status: ok, not_configured, gold_rebuilding, gold_contract_mismatch,
    database_unavailable."""
    if pool is None:
        return "not_configured", None
    try:
        return "ok", load_columns(pool)
    except GoldContractMismatch:
        return "gold_contract_mismatch", None
    except GoldMissing:
        return "gold_rebuilding", None
    except (psycopg.Error, psycopg.InterfaceError, PoolTimeout) as exc:
        return ("gold_rebuilding" if is_rebuilding(exc) else "database_unavailable"), None


def _export_summary() -> dict[str, Any]:
    """Public summary of the latest verified Parquet export, read from its manifest (no paths, no DSN)."""
    info: dict[str, Any] = {
        "format": "parquet",
        "partitioning": "fiscal_year=<YYYY>/part-00000.parquet",
        "manifest": "manifest.json",
        "contract_version": CONTRACT_VERSION,
        "note": (
            "Bulk Parquet downloads are produced by api/export_parquet.py after a verified dbt build. "
            "They are local files; this API does not serve them over HTTP."
        ),
        "available": False,
    }
    try:
        manifest = json.loads(EXPORT_MANIFEST_PATH.read_text())
    except (OSError, ValueError):
        return info
    if not isinstance(manifest, dict):
        return info
    partitions = manifest.get("partitions")
    info.update(
        {
            "available": True,
            "exported_at": manifest.get("exported_at"),
            "row_count": manifest.get("row_count"),
            "amount_sum": manifest.get("amount_sum"),
            "fiscal_years": [p.get("fiscal_year") for p in partitions if isinstance(p, dict)]
            if isinstance(partitions, list)
            else [],
        }
    )
    return info


@app.get("/healthz", include_in_schema=False)
def healthz(request: Request):
    """Liveness/readiness: 200 when gold.transaction_public is readable and matches the contract."""
    status, _ = _gold_status(request.app.state.pool)
    body = {"status": "ok" if status == "ok" else "unavailable", "database": status}
    if status == "ok":
        return body
    return JSONResponse(status_code=503, content=body, headers={"Retry-After": str(RETRY_AFTER_SECONDS)})


@app.get("/v1/meta", include_in_schema=False)
def meta(request: Request):
    """Contract version, gold status, served columns and bulk export summary."""
    status, cols = _gold_status(request.app.state.pool)
    missing = sorted(set(GOLD_CONTRACT_COLUMNS) - cols) if cols is not None else None
    return {
        "api_version": API_VERSION,
        "contract_version": CONTRACT_VERSION,
        "source": GOLD_RELATION,
        "gold_status": status,
        "gold_contract_columns_missing": missing,
        "response_fields": list(RESPONSE_FIELDS),
        "never_returned": ["payee_alias_id", "fiscal_period"],
        "transaction_types": list(TRANSACTION_TYPES),
        "payroll_components": list(masking.PAYROLL_COMPONENTS),
        "pagination": {"type": "keyset", "default_limit": DEFAULT_LIMIT, "max_limit": MAX_LIMIT},
        "docs": {"swagger_ui": "/docs", "redoc": "/redoc", "openapi": "/openapi.json"},
        "bulk_export": _export_summary(),
    }
